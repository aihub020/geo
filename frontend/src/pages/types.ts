import { WorkbenchPageKey } from "../config/navigationConfig";
import { FullDiagnosisSummary } from "../services/workbenchApi";
import { WorkspaceItem } from "../services/workspaceApi";

export interface SharedPageProps {
  workspace: WorkspaceItem;
  diagnosis: FullDiagnosisSummary | null;
  onRefreshWorkspace: () => Promise<void>;
  onJump: (
    page: WorkbenchPageKey,
    context?: { topic?: string; weakness?: string; focusPlatform?: string; mode?: "compose" | "rewrite" | "video3col" }
  ) => void;
  onNotify: (msg: string) => void;
}
