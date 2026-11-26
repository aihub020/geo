"""T-00 核心测试：零硬编码配置强校验、红线拦截与 /api/v1/health 接口契约校验。"""

from copy import deepcopy
import ast
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import (
    ChannelsConfig,
    EnvSettings,
    SettingsConfig,
    load_config_bundle,
    load_yaml_dict,
    resolve_project_path,
)
from app.main import create_app


def test_load_config_bundle_and_diatomite_pack() -> None:
    """验证全局配置与硅藻土（diatomite）行业包完整通过强类型校验。"""
    bundle = load_config_bundle()

    assert bundle.settings.app.default_industry_pack == "diatomite"
    assert "diatomite" in bundle.industry_packs

    diatomite = bundle.industry_packs["diatomite"]
    assert diatomite.name == "硅藻土及非金属矿物材料"
    assert diatomite.benchmark_enterprise is not None
    assert diatomite.benchmark_enterprise.brand_name == "森大硅藻土"

    # 验证踩坑防线 #1：目数 -> 微米非线性换算表存在且 325 目对应 45 微米
    assert "mesh_to_micrometer" in diatomite.units.nonlinear_conversions
    mesh_rule = diatomite.units.nonlinear_conversions["mesh_to_micrometer"]
    assert mesh_rule.lookup_table["325"] == 45.0

    # 验证踩坑防线 #2：全铁（Fe2O3含量 %）与溶出铁（酸溶铁 mg/kg）已拆分为独立参数
    param_map = {p.name: p for p in diatomite.units.key_parameters}
    assert "Fe2O3含量" in param_map
    assert "酸溶铁" in param_map
    assert param_map["Fe2O3含量"].canonical_unit == "percent"
    assert param_map["酸溶铁"].canonical_unit == "mg/kg"


def test_invalid_settings_and_security_guards_are_blocked() -> None:
    """验证非法阈值、权重和不为 1、明文 API Key 及共用 SQLite 文件均被启动拦截。"""
    raw_settings = load_yaml_dict(resolve_project_path("config/settings.yaml"))

    # 1. 对照组比例非法（负数）应拦截
    bad_control = deepcopy(raw_settings)
    bad_control["design"]["control_ratio_min"] = -0.1
    with pytest.raises(ValidationError):
        SettingsConfig.model_validate(bad_control)

    # 2. 蓝海机会评分权重之和不等于 1.0 应拦截
    bad_weights = deepcopy(raw_settings)
    bad_weights["opportunity"]["weights"]["demand"] = 0.90
    with pytest.raises(ValidationError, match="权重之和必须等于 1.0"):
        SettingsConfig.model_validate(bad_weights)

    # 3. channels.yaml 误填 sk- 明文密钥应拦截
    raw_channels = load_yaml_dict(resolve_project_path("config/channels.yaml"))
    bad_channels = deepcopy(raw_channels)
    bad_channels["channels"][0]["api_key_env"] = "sk-live-secret-123456"
    with pytest.raises(ValidationError, match="明文密钥"):
        ChannelsConfig.model_validate(bad_channels)

    # 4. SQLite 业务库与 Huey 队列库同名应拦截
    with pytest.raises(ValidationError, match="严禁共用同一文件"):
        EnvSettings(
            database_url="sqlite:///./data/same.db",
            huey_db_path="./data/same.db",
        )


def test_health_endpoint_contract() -> None:
    """验证 GET /api/v1/health 返回符合 SPEC.md 5.4 节契约的结构。"""
    client = TestClient(create_app())
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["message"] == "ok"

    data = body["data"]
    assert data["status"] == "healthy"
    assert data["default_industry_pack"] == "diatomite"
    assert any(p["pack_id"] == "diatomite" for p in data["loaded_industry_packs"])
    assert data["active_channels_count"] >= 1
    assert data["banned_words_count"] >= 10
    assert "colors" in data["theme_tokens"]


def _collect_required_third_party_modules(app_dir: Path) -> set[str]:
    """扫描 backend/app 下所有非 try/except ImportError 包裹的第三方顶层导入。"""
    stdlib = sys.stdlib_module_names
    required: set[str] = set()

    def _visit(node: ast.AST, in_optional_try: bool) -> None:
        if isinstance(node, ast.Try):
            handles_import_err = any(
                isinstance(h.type, ast.Name) and h.type.id in {"ImportError", "ModuleNotFoundError"}
                or (
                    isinstance(h.type, ast.Tuple)
                    and any(
                        isinstance(elt, ast.Name) and elt.id in {"ImportError", "ModuleNotFoundError"}
                        for elt in h.type.elts
                    )
                )
                for h in node.handlers
            )
            for child in node.body:
                _visit(child, in_optional_try or handles_import_err)
            for handler in node.handlers:
                _visit(handler, in_optional_try)
            for child in node.orelse + node.finalbody:
                _visit(child, in_optional_try)
            return

        if not in_optional_try:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in stdlib and top != "app":
                        required.add(top)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                top = node.module.split(".")[0]
                if top not in stdlib and top != "app":
                    required.add(top)

        for child in ast.iter_child_nodes(node):
            _visit(child, in_optional_try)

    for py_file in app_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        _visit(tree, in_optional_try=False)
    return required


def test_production_imports_declared_in_base_requirements() -> None:
    """防复发门禁：确保 backend/app 全部强制第三方导入均已声明在 requirements/base.txt 中（PITFALLS #8）。"""
    repo_root = Path(__file__).resolve().parents[2]
    req_file = repo_root / "backend" / "requirements" / "base.txt"
    app_dir = repo_root / "backend" / "app"

    declared_packages: set[str] = set()
    for line in req_file.read_text(encoding="utf-8").splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped:
            continue
        pkg_name = re.split(r"[<>=!~;\[\s]", stripped, maxsplit=1)[0].lower().replace("-", "_")
        declared_packages.add(pkg_name)

    import_to_pkg = {
        "yaml": "pyyaml",
        "docx": "python_docx",
        "multipart": "python_multipart",
    }
    required_modules = _collect_required_third_party_modules(app_dir)
    missing = [
        mod
        for mod in sorted(required_modules)
        if import_to_pkg.get(mod, mod.lower().replace("-", "_")) not in declared_packages
    ]
    assert not missing, f"以下生产代码导入未写入 backend/requirements/base.txt，将导致 Docker 容器启动崩溃: {missing}"
