using System;
using System.Diagnostics;
using System.Globalization;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace PmxMcp
{
    internal static class PreviewTimelineTools
    {
        // VMDView 0.1.1.6 ships with PE 0.2.7.3. Names below identify its public WinForms controls.
        private const string ViewType = "VmdViewLib.VMDViewForm";
        private const int SetTrackPosition = 0x0405; // TBM_SETPOS
        private const int HorizontalScroll = 0x0114; // WM_HSCROLL
        private const int ThumbPosition = 4;
        private const int EndTrack = 8;

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern IntPtr SendMessage(IntPtr hwnd, int msg, IntPtr wParam, IntPtr lParam);

        public static void Register(ToolRegistry registry, Editor editor)
        {
            registry.Add("preview_get_frame", "读取原生 VMDView 时间轴显示的当前帧和可定位范围。", Schema.None(), true,
                args => editor.Ui<object>(() => WithTimeline(editor, ReadFrame)));
            registry.Add("preview_seek_frame", "在暂停的 VMDView 中定位到指定的 VMD 帧。播放中请先调用 preview_stop。",
                Schema.Object(Json.Obj("frame", Schema.Int("目标帧，按 VMDView 时间轴计数")), "frame"), false,
                args =>
                {
                    editor.RequireWrite();
                    object value = Json.Raw(args, "frame");
                    if (!(value is int)) throw new McpToolException("frame must be a 32-bit JSON integer.");
                    int frame = (int)value;
                    return editor.Ui<object>(delegate
                    {
                        PreviewFixTools.RequireIdle();
                        return WithTimeline(editor, (bar, number, playing) => Seek(bar, number, playing, frame));
                    });
                });
        }

        private static object WithTimeline(Editor editor, Func<TrackBar, TextBox, bool, object> action)
        {
            if (!editor.Connector.View.PMDView.IsVmdViewBootup)
                throw new McpToolException("Open VMDView and load a VMD first.");
            Form view = null;
            foreach (Form form in Application.OpenForms)
            {
                if (form.GetType().FullName != ViewType || form.IsDisposed) continue;
                if (view != null) throw new McpToolException("Multiple native VMDView windows are open. Close the extra previews.");
                view = form;
            }
            if (view == null)
                throw new McpToolException("A native preview was reported open, but its timeline window is unavailable.");

            Type type = view.GetType();
            if (type.Assembly.GetName().Name != "VmdViewLib" ||
                FileVersionInfo.GetVersionInfo(type.Assembly.Location).FileVersion != "0.1.1.6")
                throw new McpToolException("Unsupported native timeline version. This adapter supports VmdViewLib 0.1.1.6 (PE 0.2.7.3).");

            Func<object> access = delegate
            {
                Control[] tracks = view.Controls.Find("trkFrame", true);
                Control[] numbers = view.Controls.Find("txtFrameIndex", true);
                TrackBar bar = tracks.Length == 1 ? tracks[0] as TrackBar : null;
                TextBox number = numbers.Length == 1 ? numbers[0] as TextBox : null;
                if (bar == null || number == null || bar.Parent == null || number.Parent != bar.Parent ||
                    bar.Orientation != Orientation.Horizontal || !bar.IsHandleCreated || !number.IsHandleCreated)
                    throw new McpToolException("The native frame slider and current-frame box are unavailable in this VMDView layout.");
                // IsPlaying is a public property of VMDViewForm; the PEPlugin connector
                // exposes Play/Stop but no playback state.
                PropertyInfo playing = type.GetProperty("IsPlaying", BindingFlags.Public | BindingFlags.Instance);
                if (playing == null || playing.PropertyType != typeof(bool) || !playing.CanRead)
                    throw new McpToolException("The native preview cannot report its playback state.");
                return action(bar, number, (bool)playing.GetValue(view, null));
            };
            return view.InvokeRequired ? view.Invoke(access) : access();
        }

        private static int DisplayedFrame(TextBox number)
        {
            int frame;
            if (!int.TryParse(number.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out frame))
                throw new McpToolException("The native current-frame box does not contain an integer.");
            return frame;
        }

        private static object ReadFrame(TrackBar bar, TextBox number, bool playing)
        {
            int frame = DisplayedFrame(number);
            if (frame < bar.Minimum || frame > bar.Maximum || (bar.Enabled && bar.Value != frame))
                throw new McpToolException("VMDView has no consistent current-frame reading. Finish any frame edit and retry.");
            return Json.Obj("current_frame", frame, "min_frame", bar.Minimum, "max_frame", bar.Maximum,
                "playing", playing, "seek_enabled", !playing && bar.Enabled && number.Enabled, "source", "VMDView");
        }

        private static object Seek(TrackBar bar, TextBox number, bool playing, int frame)
        {
            if (frame < bar.Minimum || frame > bar.Maximum)
                throw new McpToolException("frame must lie between " + bar.Minimum + " and " + bar.Maximum + ".");
            if (playing || !bar.Enabled || !number.Enabled)
                throw new McpToolException("The native frame slider is disabled. Stop playback and close any modal preview dialog first.");
            if (DisplayedFrame(number) != frame || bar.Value != frame)
            {
                // Moving the native thumb before notifying its parent gives WinForms the same
                // Scroll/ValueChanged events as a user scrub, without stealing keyboard focus.
                SendMessage(bar.Handle, SetTrackPosition, new IntPtr(1), new IntPtr(frame));
                int packed = unchecked((frame << 16) | ThumbPosition);
                SendMessage(bar.Parent.Handle, HorizontalScroll, new IntPtr(packed), bar.Handle);
                SendMessage(bar.Parent.Handle, HorizontalScroll, new IntPtr(EndTrack), bar.Handle);
            }
            if (DisplayedFrame(number) != frame || bar.Value != frame)
                throw new McpToolException("The native preview did not confirm the requested frame in both its slider and its frame box.");
            return ReadFrame(bar, number, false);
        }
    }
}
