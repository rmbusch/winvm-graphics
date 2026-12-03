using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;
using Ptr = System.IntPtr;

internal sealed class PresentWindow : Form
{
    [StructLayout(LayoutKind.Sequential)]
    private struct NativePoint
    {
        internal int X, Y;
    }

    [DllImport("user32.dll", ExactSpelling = true)]
    internal static extern bool SetProcessDPIAware();
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern Ptr OpenInputDesktop(uint flags, bool inherit, uint access);
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern Ptr GetThreadDesktop(uint thread);
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern bool CloseDesktop(Ptr desktop);
    [DllImport("user32.dll", ExactSpelling = true, CharSet = CharSet.Unicode)]
    private static extern bool GetUserObjectInformationW(Ptr handle, int index, StringBuilder data,
        uint sizeBytes, out uint neededBytes);
    [DllImport("kernel32.dll", ExactSpelling = true)]
    private static extern uint GetCurrentThreadId();
    [DllImport("wtsapi32.dll", ExactSpelling = true)]
    private static extern bool WTSQuerySessionInformationW(Ptr server, uint sessionId, int infoClass,
        out Ptr buffer, out uint bytes);
    [DllImport("wtsapi32.dll", ExactSpelling = true)]
    private static extern void WTSFreeMemory(Ptr buffer);
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern Ptr WindowFromPhysicalPoint(NativePoint point);
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern Ptr GetAncestor(Ptr window, uint flags);
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern bool SetWindowPos(Ptr window, Ptr insertAfter, int x, int y, int width, int height,
        uint flags);
    [DllImport("dwmapi.dll", ExactSpelling = true)]
    private static extern int DwmGetWindowAttribute(Ptr window, uint attribute, out uint value, uint size);

    internal PresentWindow(int width, int height, Screen monitor)
    {
        Text = "D3D11 presentation benchmark";
        AutoScaleMode = AutoScaleMode.None;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.Manual;
        ClientSize = new Size(width, height);
        Rectangle area = monitor.WorkingArea;
        if (Width > area.Width || Height > area.Height)
            throw new PresentFailure(5, "window_unavailable", "window_size",
                "The requested client size plus its border does not fit the primary display work area.");
        Location = new Point(area.Left + (area.Width - Width) / 2, area.Top + (area.Height - Height) / 2);
    }

    protected override void OnPaintBackground(PaintEventArgs args)
    {
        // D3D11 paints the entire client surface.
    }

    internal void ShowForPresentation()
    {
        Show();
        // Raise the window among normal windows without making it always-on-top.
        const uint noSize = 1, noMove = 2, noActivate = 0x10;
        SetWindowPos(Handle, Ptr.Zero, 0, 0, 0, 0, noSize | noMove | noActivate);
    }

    internal static void RequireInteractiveDesktop()
    {
        if (!Environment.UserInteractive || !HasActiveSession() || !HasInputDesktop())
            throw new PresentFailure(5, "noninteractive", "input_desktop",
                "Run from an unlocked, connected Windows desktop session.");
    }

    private static bool HasActiveSession()
    {
        Ptr buffer;
        uint bytes;
        const int wtsConnectState = 8;
        if (!WTSQuerySessionInformationW(Ptr.Zero, uint.MaxValue, wtsConnectState, out buffer, out bytes))
            return false;
        try
        {
            return buffer != Ptr.Zero && bytes >= 4 && Marshal.ReadInt32(buffer) == 0; // WTSActive
        }
        finally
        {
            WTSFreeMemory(buffer);
        }
    }

    private static bool HasInputDesktop()
    {
        const uint desktopReadObjects = 1;
        Ptr input = OpenInputDesktop(0, false, desktopReadObjects);
        if (input == Ptr.Zero)
            return false;
        try
        {
            string current = DesktopName(GetThreadDesktop(GetCurrentThreadId()));
            return current != null && string.Equals(current, DesktopName(input), StringComparison.OrdinalIgnoreCase);
        }
        finally
        {
            CloseDesktop(input);
        }
    }

    private static string DesktopName(Ptr desktop)
    {
        const int uoiName = 2;
        var name = new StringBuilder(256);
        uint ignored;
        return GetUserObjectInformationW(desktop, uoiName, name, (uint)(name.Capacity * 2), out ignored)
            ? name.ToString() : null;
    }

    internal string VisibilityProblem(Screen monitor, int width, int height)
    {
        uint cloaked;
        const uint dwmwaCloaked = 14;
        if (!Visible || WindowState == FormWindowState.Minimized ||
            (DwmGetWindowAttribute(Handle, dwmwaCloaked, out cloaked, sizeof(uint)) == 0 && cloaked != 0))
            return "The benchmark window is hidden, minimized, or cloaked.";

        Rectangle client = RectangleToScreen(ClientRectangle);
        if (client.Width != width || client.Height != height || !monitor.Bounds.Contains(client))
            return "The client area changed size or moved off its original display.";

        // Flip-model swap chains do not normally send DXGI_STATUS_OCCLUDED. Check the desktop
        // hit target on a grid inside the client area.
        for (int row = 0; row < 3; ++row)
        {
            for (int column = 0; column < 3; ++column)
            {
                var point = new NativePoint
                {
                    X = client.Left + (1 + column * 4) * client.Width / 10,
                    Y = client.Top + (1 + row * 4) * client.Height / 10
                };
                Ptr hit = WindowFromPhysicalPoint(point);
                if (hit != Handle && GetAncestor(hit, 2) != Handle) // GA_ROOT
                    return "A sampled point of the benchmark client area is obscured.";
            }
        }
        return null;
    }
}
