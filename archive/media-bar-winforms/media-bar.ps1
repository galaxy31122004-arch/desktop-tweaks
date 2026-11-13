# Always-on-top translucent media bar: previous / play-pause / next (+ close).
# Clicks do not steal focus. Drag the bar to move it. Fades in on hover.
Add-Type -ReferencedAssemblies System.Windows.Forms, System.Drawing -TypeDefinition @"
using System;
using System.Drawing;
using System.Windows.Forms;
using System.Runtime.InteropServices;

public class MediaBar : Form {
    [DllImport("user32.dll")] static extern void keybd_event(byte vk, byte scan, int flags, int extra);
    [DllImport("user32.dll")] static extern bool ReleaseCapture();
    [DllImport("user32.dll")] static extern int SendMessage(IntPtr h, int msg, int w, int l);

    const int WS_EX_NOACTIVATE = 0x08000000, WS_EX_TOOLWINDOW = 0x80;
    protected override CreateParams CreateParams {
        get { var cp = base.CreateParams; cp.ExStyle |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW; return cp; }
    }
    protected override bool ShowWithoutActivation { get { return true; } }

    const double Idle = 0.30, Active = 0.95;

    static void Press(byte vk) { keybd_event(vk, 0, 0, 0); keybd_event(vk, 0, 2, 0); }

    Label MakeBtn(string glyph, int x, Action act, int size) {
        var l = new Label();
        l.Text = glyph; l.Font = new Font("Segoe MDL2 Assets", size);
        l.ForeColor = Color.White; l.BackColor = Color.Transparent;
        l.TextAlign = ContentAlignment.MiddleCenter;
        l.Bounds = new Rectangle(x, 4, 44, 36); l.Cursor = Cursors.Hand;
        l.MouseEnter += (s, e) => l.BackColor = Color.FromArgb(70, 255, 255, 255);
        l.MouseLeave += (s, e) => l.BackColor = Color.Transparent;
        l.Click += (s, e) => act();
        return l;
    }

    public MediaBar() {
        FormBorderStyle = FormBorderStyle.None; TopMost = true; ShowInTaskbar = false;
        StartPosition = FormStartPosition.Manual; BackColor = Color.FromArgb(24, 24, 28);
        Size = new Size(4 + 44 * 4 + 4, 44); Opacity = Idle;
        var wa = Screen.PrimaryScreen.WorkingArea;
        Location = new Point(wa.Left + (wa.Width - Width) / 2, wa.Bottom - Height - 12);

        Controls.Add(MakeBtn("", 4,   () => Press(0xB1), 12));   // previous
        Controls.Add(MakeBtn("", 48,  () => Press(0xB3), 12));   // play/pause
        Controls.Add(MakeBtn("", 92,  () => Press(0xB0), 12));   // next
        Controls.Add(MakeBtn("", 136, () => Close(), 9));        // close

        // drag anywhere on the bar background
        MouseDown += (s, e) => { if (e.Button == MouseButtons.Left) { ReleaseCapture(); SendMessage(Handle, 0xA1, 2, 0); } };

        var t = new Timer(); t.Interval = 80;
        t.Tick += (s, e) => {
            bool over = Bounds.Contains(Cursor.Position);
            double target = over ? Active : Idle;
            Opacity += (target - Opacity) * 0.4;
        };
        t.Start();
    }

    protected override void OnPaint(PaintEventArgs e) {
        base.OnPaint(e);
        e.Graphics.DrawRectangle(new Pen(Color.FromArgb(80, 255, 255, 255)), 0, 0, Width - 1, Height - 1);
    }

    [STAThread] public static void Main2() {
        Application.EnableVisualStyles();
        Application.Run(new MediaBar());
    }
}
"@

[MediaBar]::Main2()
