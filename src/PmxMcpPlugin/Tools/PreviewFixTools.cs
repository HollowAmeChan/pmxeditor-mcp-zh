using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

namespace PmxMcp
{
    // Invoke the documented commands in the visible VMDView using WinForms and
    // Windows common-dialog controls. No private PE implementation is referenced.
    internal static class PreviewFixTools
    {
        private sealed class Job
        {
            public string Id, Output, Staging, Status, Message;
            public PackedPreviewTools.Tracks Packed;
            public uint Keys;
            public long Bytes;
            public IntPtr ViewHandle;
            public DateTime SaveStarted;
            public double RebuildSeconds, SaveSeconds, ValidatePublishSeconds;
        }

        private static readonly object Gate = new object();
        private static Job current;
        private static readonly Dictionary<string, Job> Jobs = new Dictionary<string, Job>();
        private static readonly Queue<string> JobOrder = new Queue<string>();
        private const int MaxWaitMs = 1000;

        internal static void RequireIdle()
        {
            lock (Gate)
                if (current != null && current.Status != "completed" && current.Status != "failed")
                    throw new McpToolException("A Fix export is already running: " + current.Id);
        }

        public static void Register(ToolRegistry registry, Editor editor)
        {
            registry.Add("preview_export_fix",
                "以原生 VMDView 菜单重新构建当前动作的 Fix 并另存为非物理 VMD。用 path 启动，"
                + "随后仅传 job_id 查询。只创建新文件。若遇到需要确认的窗口，按返回的提示处理。",
                Schema.Object(Json.Obj("path", Schema.Str("要创建的 .vmd 文件的绝对路径"),
                    "job_id", Schema.Str("查询上次启动操作返回的编号"),
                    "wait_ms", Schema.Int("查询时等待任务通知的最长毫秒数，0–1000，默认 0"))), false,
                args =>
                {
                    editor.RequireFileAccess();
                    bool poll = Json.Has(args, "job_id");
                    if (poll == Json.Has(args, "path")) throw new McpToolException("Pass exactly one of path or job_id.");
                    int waitMs = 0;
                    if (args.ContainsKey("wait_ms"))
                    {
                        object value = args["wait_ms"];
                        if (!poll || !(value is int) || (int)value < 0 || (int)value > MaxWaitMs)
                            throw new McpToolException("wait_ms requires job_id and an integer from 0 to 1000.");
                        waitMs = (int)value;
                    }
                    if (poll)
                    {
                        lock (Gate)
                        {
                            Job known;
                            if (!Jobs.TryGetValue(Json.Str(args, "job_id", ""), out known))
                                throw new McpToolException("Unknown Fix export job.");
                            if (waitMs > 0 && known.Status != "completed" && known.Status != "failed")
                                System.Threading.Monitor.Wait(Gate, waitMs);
                            return Snapshot(known);
                        }
                    }
                    return Start(editor, Json.Str(args, "path", ""), null);
                });
        }

        internal static object Start(Editor editor, string path, Func<PackedPreviewTools.Tracks> prepare)
        {
            editor.RequireFileAccess();
            editor.RequireWrite();
            if (string.IsNullOrWhiteSpace(path) || (Path.GetPathRoot(path) ?? "").Length < 3 ||
                !string.Equals(Path.GetExtension(path), ".vmd", StringComparison.OrdinalIgnoreCase))
                throw new McpToolException("Supply an absolute .vmd output path.");
            path = Path.GetFullPath(path);
            if (!Directory.Exists(Path.GetDirectoryName(path)) || File.Exists(path) || Directory.Exists(path))
                throw new McpToolException("The output must be a new file in an existing directory.");
            var id = Guid.NewGuid().ToString("N");
            var job = new Job { Id = id, Output = path, Status = "queued",
                Staging = Path.Combine(Path.GetDirectoryName(path), ".pmx-mcp-" + id + ".vmd") };
            lock (Gate)
            {
                RequireIdle();
                current = job;
                Jobs.Add(id, job);
                JobOrder.Enqueue(id);
                if (JobOrder.Count > 16) Jobs.Remove(JobOrder.Dequeue());
            }
            try
            {
                editor.Ui(delegate
                {
                    if (prepare != null) job.Packed = prepare();
                    if (!editor.Connector.View.PMDView.IsVmdViewBootup)
                        throw new McpToolException("Load a motion in VMDView first.");
                    var view = FindView();
                    EventHandler closed = delegate { Update(job, "failed", "VMDView closed before the queued export started."); };
                    view.Disposed += closed;
                    try
                    {
                        view.BeginInvoke((Action)delegate
                        {
                            view.Disposed -= closed;
                            if (!view.IsDisposed) Run(editor, view, job);
                        });
                    }
                    catch { view.Disposed -= closed; throw; }
                });
            }
            catch (Exception ex)
            {
                var cause = ex.GetBaseException();
                Update(job, "failed", cause.Message);
                if (ex != cause && cause is McpToolException)
                    throw new McpToolException(cause.Message);
                throw;
            }
            lock (Gate) return Snapshot(job);
        }

        private static object Snapshot(Job j)
        {
            if (j.Status == "exporting" && (DateTime.UtcNow - j.SaveStarted).TotalSeconds >= 6 &&
                SaveDialogs.HasModal(j.ViewHandle))
            {
                j.Status = "awaiting_dialog";
                j.Message = "VMDView is waiting for a native dialog. If prompted for a file name, enter staging_path.";
            }
            var result = Json.Obj("job_id", j.Id, "status", j.Status, "path", j.Output, "message", j.Message,
                "staging_path", j.Status == "awaiting_dialog" ? j.Staging : null,
                "max_wait_ms", MaxWaitMs, "native_timings_seconds", j.Status == "completed" ?
                    Json.Obj("rebuild", j.RebuildSeconds, "save", j.SaveSeconds,
                        "validate_publish", j.ValidatePublishSeconds) : null,
                "bytes", j.Bytes, "bone_key_count", j.Keys);
            if (j.Packed != null) result["tracks"] = j.Packed.ByCase;
            return result;
        }

        private static void Update(Job job, string status, string message)
        {
            lock (Gate)
            {
                bool changed = status != job.Status;
                job.Status = status;
                job.Message = message;
                if (changed && (status == "failed" || status == "awaiting_dialog"))
                    System.Threading.Monitor.PulseAll(Gate);
            }
        }

        private static Form FindView()
        {
            Form found = null;
            foreach (Form f in Application.OpenForms)
            {
                if (!f.Visible || !f.Text.StartsWith("VMDView", StringComparison.OrdinalIgnoreCase)) continue;
                if (found != null) throw new McpToolException("Multiple visible VMDView windows are open.");
                found = f;
            }
            if (found == null) throw new McpToolException("No visible VMDView window was found.");
            return found;
        }

        private static string Label(string text)
        {
            return System.Text.RegularExpressions.Regex.Replace(text ?? "", @"\(&.\)|&|\s|[.．…]", "");
        }

        private static ToolStripMenuItem Menu(Form form, string label)
        {
            ToolStripMenuItem match = null;
            foreach (Control control in Descendants(form))
            {
                var bar = control as MenuStrip;
                if (bar == null) continue;
                foreach (ToolStripMenuItem item in MenuItems(bar.Items))
                {
                    if (Label(item.Text) != label) continue;
                    if (match != null) throw new McpToolException("Ambiguous VMDView menu: " + label);
                    match = item;
                }
            }
            if (match == null || !match.Enabled) throw new McpToolException("Unavailable VMDView menu: " + label);
            return match;
        }

        private static IEnumerable<Control> Descendants(Control parent)
        {
            foreach (Control child in parent.Controls)
            {
                yield return child;
                foreach (Control nested in Descendants(child)) yield return nested;
            }
        }

        private static IEnumerable<ToolStripMenuItem> MenuItems(ToolStripItemCollection items)
        {
            foreach (ToolStripItem value in items)
            {
                var item = value as ToolStripMenuItem;
                if (item == null) continue;
                yield return item;
                foreach (var child in MenuItems(item.DropDownItems)) yield return child;
            }
        }

        private static void Run(Editor editor, Form view, Job job)
        {
            bool ownStaging = false;
            try
            {
                var rebuild = Menu(view, "Fix再構築");
                var playback = Menu(view, "Fixモーションで再生");
                var save = Menu(view, "現在のFixモーションを非物理化保存");
                if (!Menu(view, "物理演算").Checked)
                    throw new McpToolException("Enable VMDView physics before exporting a physics Fix.");
                editor.Connector.View.PMDView.StopVmdView();
                if (playback.Checked) playback.PerformClick();
                if (playback.Checked) throw new McpToolException("Could not leave the previous Fix playback.");
                Update(job, "rebuilding", null);
                var clock = Stopwatch.StartNew();
                rebuild.PerformClick();
                double rebuildSeconds = clock.Elapsed.TotalSeconds;
                if (view.IsDisposed || !playback.Checked)
                    throw new McpToolException("VMDView did not enable Fix playback after rebuilding.");
                if (File.Exists(job.Staging)) throw new IOException("Temporary output already exists.");
                ownStaging = true;
                lock (Gate) { job.ViewHandle = view.Handle; job.SaveStarted = DateTime.UtcNow; job.Status = "exporting"; }
                clock.Restart();
                using (var dialogs = new SaveDialogs(view, job)) save.PerformClick();
                double saveSeconds = clock.Elapsed.TotalSeconds;
                clock.Restart();
                if (!File.Exists(job.Staging))
                    throw new McpToolException("Native export was cancelled or did not create the requested temporary file.");
                long bytes;
                uint keys = CheckVmd(job.Staging, out bytes);
                if (job.Packed != null) job.Packed.CheckExport(job.Staging);
                File.Move(job.Staging, job.Output);
                lock (Gate)
                {
                    job.Keys = keys;
                    job.Bytes = bytes;
                    job.RebuildSeconds = rebuildSeconds;
                    job.SaveSeconds = saveSeconds;
                    job.ValidatePublishSeconds = clock.Elapsed.TotalSeconds;
                    job.Status = "completed";
                    job.Message = null;
                    System.Threading.Monitor.PulseAll(Gate);
                }
            }
            catch (Exception ex) { Update(job, "failed", ex.GetBaseException().Message); }
            finally
            {
                try { if (ownStaging && File.Exists(job.Staging)) File.Delete(job.Staging); }
                catch (IOException ex) { Log.Error("Could not remove the Fix export staging file", ex); }
                catch (UnauthorizedAccessException ex) { Log.Error("Could not remove the Fix export staging file", ex); }
            }
        }

        // Native Save has returned. Reject empty/truncated output before committing it.
        // VMD 0002: header, model name, bone/morph/camera/light/shadow/IK tables.
        private static uint CheckVmd(string path, out long bytes)
        {
            using (var r = new BinaryReader(File.Open(path, FileMode.Open, FileAccess.Read, FileShare.None)))
            {
                bytes = r.BaseStream.Length;
                if (Encoding.ASCII.GetString(r.ReadBytes(30)).TrimEnd('\0') != "Vocaloid Motion Data 0002")
                    throw new InvalidDataException("Native output has no VMD 0002 header.");
                r.BaseStream.Position = 50;
                uint bones = SkipTable(r, 111);
                if (bones == 0) throw new InvalidDataException("Native output contains no bone keys.");
                SkipTable(r, 23);
                long tail = r.BaseStream.Position;
                try { CheckTail(r, false); }
                catch (EndOfStreamException)
                {
                    // Observed on genuine PE 0273 Fix exports with IK switches:
                    // display/IK records come before the three scene tables.
                    r.BaseStream.Position = tail;
                    CheckTail(r, true);
                }
                return bones;
            }
        }

        private static void CheckTail(BinaryReader r, bool ikFirst)
        {
            if (ikFirst) SkipIk(r);
            foreach (int size in new[] { 61, 28, 9 })
                if (r.BaseStream.Position < r.BaseStream.Length) SkipTable(r, size);
            if (!ikFirst && r.BaseStream.Position < r.BaseStream.Length) SkipIk(r);
            if (r.BaseStream.Position != r.BaseStream.Length)
                throw new EndOfStreamException("Inconsistent VMD table lengths.");
        }

        private static void SkipIk(BinaryReader r)
        {
            uint displays = r.ReadUInt32();
            for (uint i = 0; i < displays; ++i)
            {
                r.ReadUInt32();
                r.ReadByte();
                SkipTable(r, 21);
            }
        }

        private static uint SkipTable(BinaryReader r, int recordSize)
        {
            uint count = r.ReadUInt32();
            long length = (long)count * recordSize;
            if (length > r.BaseStream.Length - r.BaseStream.Position) throw new EndOfStreamException("Truncated VMD table.");
            r.BaseStream.Seek(length, SeekOrigin.Current);
            return count;
        }

        // Only operate on recognized native dialogs belonging to this VMDView's UI
        // thread and owner chain. The Windows save button is IDOK in every locale.
        private sealed class SaveDialogs : IDisposable
        {
            private readonly Form view;
            private readonly Job job;
            private readonly Timer timer = new Timer();
            private readonly HashSet<IntPtr> handled = new HashSet<IntPtr>();
            private const int IdOk = 1, Click = 0x00f5;

            public SaveDialogs(Form view, Job job)
            {
                this.view = view;
                this.job = job;
                timer.Interval = 40;
                timer.Tick += Tick;
                timer.Start();
            }

            public void Dispose() { timer.Dispose(); }

            // Polling runs on the MCP worker, including when a native modal loop
            // temporarily stops dispatching WinForms timer events.
            public static bool HasModal(IntPtr view)
            {
                if (view == IntPtr.Zero || IsWindowEnabled(view)) return false;
                uint process;
                uint thread = GetWindowThreadProcessId(view, out process);
                bool found = false;
                EnumThreadWindows(thread, delegate(IntPtr h, IntPtr unused)
                {
                    found = IsWindowVisible(h) && Class(h) == "#32770" && OwnedBy(h, view);
                    return !found;
                }, IntPtr.Zero);
                return found;
            }

            private void Tick(object sender, EventArgs args)
            {
                if (view.IsDisposed) return;
                EnumThreadWindows(GetCurrentThreadId(), delegate(IntPtr h, IntPtr unused)
                {
                    if (h == view.Handle || !IsWindowVisible(h) || !IsWindowEnabled(h) || Class(h) != "#32770") return true;
                    if (!OwnedBy(h, view.Handle))
                    {
                        if (!view.Enabled || !IsWindowEnabled(view.Handle))
                            Update(job, "awaiting_dialog", "Confirm the native export in PE. In Save As enter staging_path.");
                        return true;
                    }
                    if (handled.Contains(h)) return true;
                    var ok = GetDlgItem(h, IdOk);
                    string title = TextOf(h);
                    string body = "";
                    IntPtr edit = IntPtr.Zero;
                    IntPtr onlyButton = IntPtr.Zero;
                    int buttonCount = 0;
                    EnumChildWindows(h, delegate(IntPtr c, IntPtr unusedChild)
                    {
                        string type = Class(c);
                        if (type == "Static") body += TextOf(c);
                        if (type == "Edit" && IsWindowVisible(c) && IsFileNameField(h, c)) edit = c;
                        if (type == "Button" && IsWindowVisible(c))
                        {
                            onlyButton = c;
                            ++buttonCount;
                        }
                        return true;
                    }, IntPtr.Zero);
                    bool warning = title == "注意" && body.IndexOf("非物理化モーションへの変換", StringComparison.Ordinal) >= 0;
                    bool done = title == "結果" && body.Trim() == "保存完了" && File.Exists(job.Staging);
                    // On Chinese Windows the single 确定 button of PE's message
                    // boxes can have control ID 2. The common file dialog uses IDOK.
                    if (warning || done) ok = buttonCount == 1 ? onlyButton : IntPtr.Zero;
                    if (ok != IntPtr.Zero && IsWindowEnabled(ok) &&
                        (warning || done || (edit != IntPtr.Zero && IsSaveTitle(title))))
                    {
                        if (edit != IntPtr.Zero && !warning && !done &&
                            (!SetWindowText(edit, job.Staging) || TextOf(edit) != job.Staging))
                        {
                            Update(job, "awaiting_dialog", "Enter staging_path in the native Save As dialog.");
                            return true;
                        }
                        if (PostMessage(ok, Click, IntPtr.Zero, IntPtr.Zero))
                        {
                            handled.Add(h);
                            Update(job, "exporting", null);
                        }
                    }
                    else Update(job, "awaiting_dialog", "Confirm the native export in PE. In Save As enter staging_path.");
                    return true;
                }, IntPtr.Zero);
            }

            private static bool IsSaveTitle(string t)
            {
                return t == "Save As" || t == "另存为" || t == "另存為" || t == "名前を付けて保存" ||
                       t == "保存" || t == "保存为" || t == "VMD保存" || t == "Vmd保存";
            }

            private static bool IsFileNameField(IntPtr dialog, IntPtr edit)
            {
                var combo = GetParent(edit);
                if (GetDlgCtrlID(edit) == 1001 && Class(combo) == "ComboBox" &&
                    Class(GetParent(combo)) == "FloatNotifySink" &&
                    TextOf(edit).EndsWith("_fix.vmd", StringComparison.OrdinalIgnoreCase)) return true;
                IntPtr parent = edit;
                while (parent != IntPtr.Zero && parent != dialog)
                {
                    int id = GetDlgCtrlID(parent);
                    if (id == 0x47c || id == 0x480) return true; // cmb13 / edt1 in the file dialog
                    parent = GetParent(parent);
                }
                return false;
            }

            private static bool OwnedBy(IntPtr h, IntPtr owner)
            {
                for (IntPtr p = GetWindow(h, 4); p != IntPtr.Zero; p = GetWindow(p, 4))
                    if (p == owner) return true;
                return false;
            }

            private static string Class(IntPtr h) { var s = new StringBuilder(80); GetClassName(h, s, s.Capacity); return s.ToString(); }
            private static string TextOf(IntPtr h)
            {
                int size = Math.Min(32767, GetWindowTextLength(h));
                var s = new StringBuilder(size + 1);
                GetWindowText(h, s, s.Capacity);
                return s.ToString();
            }
            private delegate bool EnumProc(IntPtr h, IntPtr state);
            [DllImport("user32.dll")] private static extern bool EnumThreadWindows(uint id, EnumProc proc, IntPtr state);
            [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
            [DllImport("user32.dll")] private static extern bool EnumChildWindows(IntPtr h, EnumProc proc, IntPtr state);
            [DllImport("user32.dll")] private static extern IntPtr GetDlgItem(IntPtr h, int id);
            [DllImport("user32.dll")] private static extern int GetDlgCtrlID(IntPtr h);
            [DllImport("user32.dll")] private static extern IntPtr GetParent(IntPtr h);
            [DllImport("user32.dll")] private static extern IntPtr GetWindow(IntPtr h, uint cmd);
            [DllImport("user32.dll")] private static extern bool IsWindowEnabled(IntPtr h);
            [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr h);
            [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(IntPtr h, StringBuilder text, int count);
            [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowTextLength(IntPtr h);
            [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr h, StringBuilder text, int count);
            [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern bool SetWindowText(IntPtr h, string text);
            [DllImport("user32.dll")] private static extern bool PostMessage(IntPtr h, int msg, IntPtr w, IntPtr l);
            [DllImport("kernel32.dll")] private static extern uint GetCurrentThreadId();
        }
    }
}
