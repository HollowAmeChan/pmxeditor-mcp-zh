using System;
using System.IO;

namespace PmxMcp
{
    internal static class PreviewTools
    {
        public static void Register(ToolRegistry registry, Editor editor)
        {
            registry.Add("preview_load_vmd", "用当前编辑中的模型和指定的 VMD 打开 PE 原生 VMDView。再次调用可载入最新的模型快照。",
                Schema.Object(Json.Obj("path", Schema.Str("VMD 动作文件的绝对路径")), "path"), false,
                args =>
                {
                    editor.RequireWrite();
                    editor.RequireFileAccess();
                    string path = Json.Str(args, "path", "");
                    if (string.IsNullOrWhiteSpace(path) || (Path.GetPathRoot(path) ?? "").Length < 3 ||
                        !string.Equals(Path.GetExtension(path), ".vmd", StringComparison.OrdinalIgnoreCase) || !File.Exists(path))
                        throw new McpToolException("Supply an existing absolute VMD file path.");
                    path = Path.GetFullPath(path);
                    return editor.Ui<object>(delegate
                    {
                        PreviewFixTools.RequireIdle();
                        editor.LoadPreviewMotion(path);
                        if (!editor.Connector.View.PMDView.IsVmdViewBootup)
                            throw new McpToolException("VMDView did not open.");
                        return Json.Obj("view_open", true, "motion", path);
                    });
                });
            registry.Add("preview_play", "播放已载入的 VMD。", Schema.None(), false, args => Command(editor, true));
            registry.Add("preview_stop", "停止当前 VMD 播放。", Schema.None(), false, args => Command(editor, false));
            registry.Add("preview_status", "查询 VMDView 是否打开以及宿主 PE 的进程号。", Schema.None(), true,
                args => editor.Ui<object>(delegate
                {
                    using (var process = System.Diagnostics.Process.GetCurrentProcess())
                        return Json.Obj("view_open", editor.Connector.View.PMDView.IsVmdViewBootup, "process_id", process.Id);
                }));
        }

        private static object Command(Editor editor, bool play)
        {
            editor.RequireWrite();
            return editor.Ui<object>(delegate
            {
                PreviewFixTools.RequireIdle();
                var view = editor.Connector.View.PMDView;
                if (!view.IsVmdViewBootup) throw new McpToolException("Load a VMD into VMDView first.");
                if (play) view.PlayVmdView();
                else view.StopVmdView();
                return Json.Obj("command_sent", play ? "play" : "stop", "view_open", view.IsVmdViewBootup);
            });
        }
    }
}
