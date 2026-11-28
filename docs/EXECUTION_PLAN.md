# GEO 工作台 · 清创归位与真数据打通终极施工军令状（EXECUTION_PLAN.md）

> **致施工模型的最高死命令（开工前必读，违者直接判定交付失败）**：
> 1. **直接动手执行，禁止先发冗长的《实施计划》等老板确认**！严格按本军令状「阶段一 → 阶段五」顺序一口气在原文件上修通并自检通过后再汇报。
> 2. **绝对禁止另起炉灶新建平行 Service / Generator 文件**！必须在现有 21 张数据库表与原核心文件上直接修复打通；凡本清单要求物理删除的造假文件、假 SVG 图表坐标、假模板函数，**一行不留全部删净**。
> 3. **宁可诚实留白，绝不准造假兜底**：没跑复测就不准画增长折线、没接日志就不准画蜘蛛雷达图、官网没写就不准编证书和型号、不准拿公司名拼采购词、不准拿网页搜品牌词冒充 AI 引用排行榜！

---

## 阶段一：环境补齐、造假文件物理清创与数据库消肿

### 1.1 补齐虚拟环境漏装的开源依赖 & 启动支撑容器
1. 在 `e:\GEO\.venv` 中检查并补装缺失包：`instructor`、`extruct`、`rapidocr-onnxruntime`（同步核对 `backend/requirements/base.txt`）；
2. 检查本地 Docker Desktop 是否已运行；若已运行，仅启动三个外部支撑容器（**严禁重打包前后端镜像**）：
   ```powershell
   docker compose up -d searxng changedetection rsshub
   ```
   并核对 `config/searxng/settings.yml` 中 `search.formats` 包含 `json`，确保 `http://localhost:18080/search?q=硅藻土&format=json` 可返回真实 JSON 结果。

### 1.2 物理删除造假文件与死代码清单（必须物理清除）
1. **物理删除** `backend/app/generators/nine_platform_compiler.py`（6 平台共用 `else:` 字符串填空八股文造假源头），同步修改 `backend/app/api/v1/assets.py` 将编译路由切回升级后的 `asset_generator.py`；
2. **清理前端全部硬编码假图表与死文案**：
   - 删除 `frontend/src/pages/WorkbenchPagesA.tsx` 第 1086~1164 行用 `baseScore + i * 2` / `(i - 7) * 4.5` 画死的 16 周升温曲线与 `+125%` 假标签；
   - 删除 `frontend/src/pages/WorkbenchPagesA.tsx` 第 1246~1254 行写死的 4 句 `devChecklistText` 空话；
   - 删除 `frontend/src/pages/WorkbenchPagesB.tsx` 第 1100~1121 行写死 `points="130,48 195,96..."` 的假五维蜘蛛雷达图；
   - 删除 `frontend/src/pages/WorkbenchPagesB.tsx` 第 1230~1273 行写死 `points="40,130 160,124..."` 的假推荐增长曲线与写死的“整改前/整改后”宣传空话；
   - 检查 `frontend/src/components/` 下旧版组件：若其逻辑已完整整合进标准页面且不再被任何路由引用，清理孤立未引用死文件；若直接挂载复用（如 `RetestComparisonPanel.tsx`），确保样式与新左栏卡片框架完全统一。

### 1.3 本地数据库脏分身与垃圾词清理（一次性修复脚本或迁移清理）
编写并执行一次幂等数据库清洗逻辑（集成进后台「一键清理脏数据」接口并在验收前对 `data/geo.db` 跑通一次）：
1. 删除纯测试垃圾工作区（`模拟公司`、`测试智能分选设备厂`、`V6测试精密过滤厂` 及名字带多余空格的 `森大硅藻 土`）；
2. 合并重复的「森大硅藻土」分身工作区：保留包含真实阿里云百炼 20 条联网 `answer_records` 与插件校准记录的主工作区（`1c0f0d08...`），将其 `contact_hook.website` 设为 `http://chinagzt.com`，删除其余空壳分身；
3. 清理 `questions` 表中含自身企业名拼接的自嗨词（如 `森大硅藻土源头生产厂家推荐`、`森大硅藻土的硅藻土...`）及字典垃圾词（如 `森怎么读_森的拼音 - 新华字典`）；
4. 清理 `entities` 表中被截断的残缺假同行名（如 `材料有限公司`、`硅藻土材料有限公司`）及 `sogou.com/link`、`steelcn.cn` 黄页混杂假域名。

---

## 阶段二：左侧白卡分组导航重塑 + 左下角工具探活卡修复

### 2.1 修复 `/api/v1/health` 阻塞与左下角 `0 项在线` Bug（原位修改 `backend/app/api/v1/health.py`）
- **根因修复**：**严禁在 FastAPI 请求内调用 `sync_playwright()`**（在异步事件循环内会抛异常返回 `False` 并拖慢响应）！
  - 改为纯文件系统极速检查：`importlib.util.find_spec("playwright") is not None` 且检查默认浏览器缓存目录（Windows `LOCALAPPDATA/ms-playwright` 或 Linux `~/.cache/ms-playwright`）下存在 `chromium*` 目录；
  - 对 `searxng`、`changedetection`、`rsshub` 使用 `concurrent.futures.ThreadPoolExecutor(max_workers=3)` 并发发起 `timeout=0.8s` 的 HTTP 探活（总耗时控制在 1 秒以内！）；
  - 新增返回 `llm_gateway` 状态：检查 `.env` 中 `DASHSCOPE_API_KEY` / `DEEPSEEK_API_KEY` 是否已配置有效非占位符密钥（绝不回传明文 Key）。

### 2.2 升级左侧边栏为钦定「白底圆角分组卡片 + 实时工具预算底卡」（原位修改 `navigationConfig.ts`、`App.tsx`、`workbench.css`）
1. **视觉结构严格对齐整合效果图左栏质感**：
   - 侧边栏背景 `#F6F8FB`，每个分组为独立白底圆角卡片（`background: #FFFFFF; border: 1px solid #E6EBF2; border-radius: 14px; padding: 10px`）；
   - 分组头部左侧为加粗组名（如 `总览`、`发现`、`诊断`、`执行`、`验证`），右侧紧跟浅蓝圆角编号胶囊（`00`、`01–03`、`04–06`、`07–08`、`09–10`）；
   - 菜单项左侧为 `28×28px` 浅灰圆角方框简洁 SVG 线性图标（替换花哨 Emoji），激活态深蓝左竖条 + 浅蓝底高亮，右侧显示真实待办/异常数字胶囊（如全网体检硬伤数、待排雷错参数）。
2. **定型后的 5 组 10 页菜单配置**：
   - **总览 `00`**：`工作台首页` (`home`)
   - **发现 `01–03`**：`企业数字家底` (`brain`)、`采购词与痛点库` (`keywords`)、`行业行情与蓝海` (`radar`)
   - **诊断 `04–06`**：`AI 监测与排雷` (`monitor`)、`全网阵地体检` (`audit`)、`同行拆解对比` (`competitors`)
   - **执行 `07–08`**：`分平台内容车间` (`content`)、`基建整改与台账` (`execution`)
   - **验证 `09–10`**：`前后效果对比` (`results`)、`项目交付报告` (`reports`)
3. **左下角实时工具调用与预算状态卡**：
   - 实时展示：`🟢/🟠 核心引擎 X/6 在线`（点击弹出各工具真实状态明细）、`阿里百炼联网 🟢/🔴 ｜ SearXNG搜索 🟢/🔴`、`Crawl4AI深爬 🟢/🔴 ｜ 画册识图 🟢/🔴`；
   - 底部实时拉取 `/api/v1/workspaces/{id}/budget-summary` 显示：`本月 API 实耗 ¥X.XX / 预算 ¥XXX`（删掉任何“演示数据”字样）。

---

## 阶段三：后端 5 大核心业务链路原位修复与升级

### 3.1 官网 2 层穿透深爬 + 顺藤摸瓜抓 1688 + 阿里大模型提纯与原站挑错（修改 `full_diagnosis_service.py` & `website_auditor.py`）
1. **2 层栏目穿透爬虫**：
   - 第 1 跳抓首页后，对识别为 `products`、`about`、`certs` 的栏目页（如 `chinagzt.com/gb/books.asp?cid=49`），**必须继续解析该页内的同域名二级子链接**（如《产品技术指标》《产品应用范围》等内页），同时严格限制新闻列表详情页（`news` 类最多抓 2 篇检查最后更新年份即可，严禁抓十几篇《感恩节》旧闻充数！）；
   - **捕获官方 B2B 外链**：解析首页/联系页中锚文本含 `阿里巴巴`、`1688`、`旺铺`、`官方商城` 的外链并记录到企业官方阵地；若网页内包含产品参数大图，支持调用 `RapidOCR` 或百炼 `qwen-vl` 识图提取表格文字。
2. **大模型结构化家底提取 + 原页硬伤抓现行（严禁无中生有）**：
   - 将抓回的干净页面文本交由已配置的百炼模型（遵循 JSON Schema 结构化输出）：
     - **提取已有真实事实**：公司定位简介（自动剔除老站逗号堆词口号）、产区与各地仓储配送中心、真实产品系列与量化指标行、真实提及的资质证书 → 写入 `FactCard`（挂载具体内页真实 URL）；
     - **输出 `missing_core_fields`（缺失家底清单）**：对照该行业关键采购要素（如具体牌号渗透率/粒径公差表、食品级 SC 许可证编号、进口牌号平替对应表），凡网页未明确写出的，**一律放入 `missing_core_fields` 返回前端标红提醒人工补填，严禁编造**；
     - **输出 `content_defects`（原站致命硬伤清单）**：自动揪出原网页正文中的**科学/行业常识笔误（例如 `si02(氧化钠)`）**、**新广告法绝对化禁用词（例如 `亚洲第一`、`唯一`）**、**内容陈旧断更（例如最新文章停留在 `2011` 年）**，连同原内页 URL 一并写入 `PresenceAudit(dimension='website').issues_json`！

### 3.2 真采购词与工艺痛点词双轨挖掘（修改 `question_service.py` & `full_diagnosis_service.py`）
1. **严禁品牌自嗨拼词**：彻底删除把 `company_name` 当词根拼后缀的代码！若尚未提取到具体产品词，必须先从行业包种子词或提示用户填写 1 个核心品类词（如 `硅藻土助滤剂`）再挖词；
2. **双路真源采集 + 大模型语义守门员**：
   - **路 A（买前寻源比价词）**：用纯净品类/产品词请求百度/搜狗/1688 真实下拉联想接口；
   - **路 B（用中工艺排障痛点词）**：通过 `SearXNG` 搜索 `"{产品词}" (故障 OR 怎么解决 OR 原因 OR 选型 OR 浑浊 OR 避坑)` 抓取知乎、百度知道、行业社区中的真实买家求助帖标题，结合已导入的脱敏客户询盘；
   - **大模型批量语义质检过滤**：将候选词批量过一次轻量大模型分类器（单次请求即可批处理 30 条），**强制剔除字典拼音词、游戏动漫词、股票新闻词及纯学生百科定义词**，精准标注 `intent`（`supplier`/`pricing` 归入买前寻源；`troubleshooting`/`selection`/`comparison` 归入工艺痛点）与 `buyer_role` 入库。

### 3.3 全面复活 AI 联网批量采样、插件回传闭环与「真 Citation Map」（修改 `run_service.py`、`full_diagnosis_service.py`、`MonitorPage`）
1. **修复 `run_service.list_runs` 字段缺失**：联表查询 `Channel`，在每条批次返回字典中补齐 `channel_key`、`channel_name`、`provider`、`kind`、`valid_records_count`，彻底修通插件回传后前端立即识别并点亮 `✅ 已实测` 状态！
2. **前端 `04 AI 监测与排雷` 恢复批量实测控制台**：
   - 支持直接勾选词库（若未冻结支持一键创建并冻结本期考核题集 `QuestionSet`）→ 选择模型通道（阿里云百炼千问联网 / DeepSeek 联网等，清晰显示预估调用次数与预计金额）→ 点击确认发起真实联网采样并自动运行 `judge_service.judge_monitoring_run`；
   - 保留浏览器插件一键同步指引，并新增**「查看实测问答原文与截图明细」抽屉**及**「低置信度判定人工复核」面板**。
3. **重写 `build_citation_map` 为 100% 真实 AI 引用统计**：
   - 查询当前工作区下关联非品牌采购题的 `Citation` 记录（来自 API 联网回答返回的真实 `search_results` URL 及浏览器插件抓回的 AI 参考链接），统计各域名被 AI 引用的真实次数、占比、信源分类（我方官网及商铺 / 同行官网 / 知乎公众号等自媒体 / 1688爱采购等B2B / 标准百科）及高频被引用的具体文章 URL！
   - 若该工作区尚未跑过任何 AI 联网实测或插件采集，此处诚实显示「尚未采集 AI 联网回答，请点击上方『一键发起 AI 联网实测』获取真实 AI 引用网站榜单」，**严禁拿普通网页搜公司名的结果冒充**！

### 3.4 同行真拆解联动与全网独立语法体检（修改 `workspaces.py`、`workspace_service.py`、`audit_service.py`）
1. **新增/打通按问题查看跨通道同行推荐接口** `GET /api/v1/workspaces/{id}/questions/{question_id}/competitor-comparison`（或在 `runs` 聚合接口返回）：
   - 当用户在 `06 同行拆解对比` 右上角切换任意采购问题时，前端真实请求该题在各 AI 通道的最新回答、我方排名、被推荐的同行名单、AI 推荐原话片段及该回答引用的网址，动态渲染对比表！
2. **同行实体与官网防污染清洗**：
   - 提取候选同行时，若候选词是我方名称或别名的子串（如 `森大硅藻土材料有限公司` 里的 `硅藻土材料有限公司`、`材料有限公司`），一律丢弃；
   - 自动抽取同行对比矩阵（`update_entity_matrix_values(auto_extract=True)`）时，使用 `Crawl4AI` / `Trafilatura` 读取同行真实独立域名网页 + 百炼大模型按当前自定义表头列精准抽取，有明确依据的填入并标明来源，未提及的留空供人工整理确认。
3. **全网阵地独立精准检索**：
   - `probe_all_platforms_real` 严禁把多个平台名拼在同一个查询里！必须利用本地 `SearXNG` 按各平台域名使用独立搜索词（如 `"{公司全称}" OR "{核心品牌词}" site:zhihu.com`），并在返回数据中附带 `search_query` 与 `verify_search_url`，让前端每张体检卡都能展示**「搜了什么词 + 点此去搜索引擎亲眼核验」**！

### 3.5 同源多态真大模型内容车间（带透明 Prompt 编辑器）+ 官网傻瓜成品工具（修改 `asset_generator.py`、`assets.py`、`ContentWorkshopPage`）
1. **在 `asset_generator.py` 中实现大模型驱动的分平台真格式编译器**：
   - 读取 `config/platform_preferences.yaml`（补齐全部目标平台配方与默认 Prompt 模板），提供接口：
     - `GET /api/v1/workspaces/{id}/platform-prompts` & `PUT /api/v1/workspaces/{id}/platform-prompts/{platform_key}`：允许用户在前端随时查看、修改、重置任一平台的写作提示词与结构要求！
     - `POST /api/v1/workspaces/{id}/assets/compile-platform`：接收 `platform_key`、`question_id`（或主题）、**勾选的 `fact_card_ids` 列表**、`competitor_weakness`、可选临时 `custom_prompt`，拼装企业已核验参数、业务边界规则与行业工程背景，调用阿里云百炼大模型生成真正符合该 AI 生态偏好的高信息密度内容（严禁 SEO 堆词，必须含具体工况边界、量化参数对比表、排障推导与安全小试话术），再渲染为各平台原生可用格式（微信内联样式 HTML、百度内嵌 `FAQPage` JSON-LD 微数据 HTML、1688 纯文本键值规格块、豆包独立问答切片卡等），并通过 `compliance_gate.py` 违禁词校验！
2. **升级 `SiteFixPackAssetGenerator` 为「官网傻瓜复制成品工坊」（用于 `08 基建整改与台账`）**：
   - 基于工作区已核验的 `FactCard` 与原站体检出的错字/违禁词，一键生成 **5 个独立可一键复制/下载的成品代码块**：
     1. **产品纯文字 HTML `<table>` 规格总表代码**（自带干净内联边框样式，直接粘贴进老网站后台富文本源码即可彻底解决图片参数盲区）；
     2. **修正错字与违禁词后的标准首页/产品页 TDK（`<title>` + `<meta description>`）与合规版《关于我们》正文**；
     3. **嵌入本厂真实参数与高频采购问答的 `<script type="application/ld+json">` 微数据代码块**；
     4. **放行主流搜索与 AI 爬虫的 `robots.txt` 标准全文**；
     5. **面向 AI Agent 自主寻源的 `llms.txt` 与 `catalog.json`（在线预览 + 一键打包下载）**。
3. **L1 托管档案子站管理归位后台（修改 `SystemAdminPage.tsx` & `08 基建整改与台账`）**：
   - 将子站编译、站长推送、停费降级/下线及真实 Nginx 访问日志粘贴解析迁移至 `⚙️ 系统管理后台` 独立菜单；前台第 08 页仅保留干净的「已托管上线档案页预览链接 + 分工况领样暗号配置」与「外发链接收录/引用追踪台账」。
4. **第 09 页《前后效果对比》接回真实批次对比引擎**：
   - 直接调用 `/api/v1/workspaces/{id}/metrics/diff` 与 `/api/v1/workspaces/{id}/metrics/timeline`（复用或整合 `RetestComparisonPanel.tsx`），真实展示基线批次 vs 复测批次逐题 AI 原话左右高亮对比及真实动作标线趋势图；仅有 1 轮批次时诚实展示基线首轮各题真实 AI 回答原文存证列表与「发起复测」快捷按钮。

---

## 阶段四：防糊弄硬性自检与「森大硅藻土」全链路真数据验收死标准

施工完成后，小弟在向老板汇报前**必须逐条跑通以下 6 项硬核自检（缺一项不准交卷）**：

1. **零假代码全局扫描（必须返回 0 命中）**：
   - `nine_platform_compiler.py` 已物理删除；
   - 前端 `src/` 全目录搜索硬编码假 SVG 坐标（`points="130,48`、`points="40,130`、`baseScore + i * 2`、`devChecklistText`、`已模拟`）结果必须为 **0**！
2. **左下角引擎状态灯秒级全绿验证**：
   - 打开 `GET /api/v1/health`，响应时间 `< 1.5s`，`crawl4ai`、`trafilatura`、`document_parser`、`searxng`、`changedetection`、`rsshub`、`llm_gateway` 如实显示 `online`，页面左下角状态卡不再显示 `0 项在线`！
3. **森大官网（`http://chinagzt.com`）真深爬与挑错验真**：
   - 对「森大硅藻土」执行深度采集后，必须在「00 工作台首页 / 05 全网阵地体检」真实抓现行报出官网 `books.asp?cid=49` 的 **`si02(氧化钠)` 笔误**与 `books.asp?cid=30` 的 **`亚洲第一 / 唯一` 广告法违禁词**；且 `FactCard` 中无任何 `2011/1/16` 新闻日期脏行，缺失的 SC 证号等诚实列在待人工补填提示中。
4. **词库、AI 联网实测、真 Citation Map 与同行切换联动验真**：
   - `02 采购词与痛点库` 零公司名自嗨词、零《新华字典》废词，买前寻源词与工艺痛点词分栏清晰；
   - `04 AI 监测与排雷` 跑通真实百炼联网采样，插件回传记录正确显示 `✅ 已实测` 且点开能看原文；`Citation Map` 100% 来自 AI 回答真实 `citations` 链接（绝无汉典、古诗词网、森空岛游戏站）；
   - `06 同行拆解对比` 右上角切换不同采购问题时，下方同行推荐排名与 AI 原话**真实随之改变**，同行列表无“材料有限公司”等残缺假名。
5. **分平台真写作（带 Prompt 修改）与官网傻瓜代码包验真**：
   - 在 `07 分平台内容车间` 下拉选 1 个词、勾选 2 条森大参数卡，分别生成「DeepSeek 技术白皮书」与「字节豆包问答卡」——两篇的**结构、段落形态、切入角度必须截然不同**，且点开右上角 Prompt 抽屉修改一句要求后重新生成真实生效；
   - 在 `08 基建整改与台账` 点击生成官网改造包，能直接复制包含森大真实参数的 HTML `<table>` 代码与合法 `JSON-LD` 代码。
6. **自动化单测与前端生产构建双绿**：
   - `pytest`（使用离线 Mock，不乱扣 API 费）全绿通过；
   - `frontend` 执行 `npm run build` 零 TypeScript 报错通过。
