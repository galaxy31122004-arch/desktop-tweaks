import AppKit
import QuartzCore

// MARK: - claude: Clawd + live status

/// Smooth effects run on Core Animation (GPU, ~0 CPU); the text only redraws when it changes.
final class ClaudeWidget: Widget {
    override class var defaultWidth: CGFloat { 286 }
    override var wantsAnimation: Bool { true }

    private let clawdView = ClawdView(frame: NSRect(x: 1, y: 0, width: 50, height: 30))
    private var tapMood: (Clawd.Mood, Double)?
    private var quip: (String, Double)?
    private let pokes = ClawdPokes()
    private var lastKind: ClaudeMonitor.Kind = .idle
    private var kindChangedAt = Clock.t()
    private var lastText = ""
    private var lastClawd = 0.0
    private var effectsKind: ClaudeMonitor.Kind?

    // Core Animation effect layers
    private let scanTrack = CALayer()
    private let scanGlow = CAGradientLayer()
    private let border = CAShapeLayer()
    private let wash = CALayer()

    override func setup() {
        clawdView.wantsLayer = true
        addSubview(clawdView)
    }

    override func layout() {
        super.layout()
        guard let root = layer, !Clock.isDemo else { return }
        if scanTrack.superlayer == nil {
            for l in [wash, scanTrack, scanGlow, border] { root.addSublayer(l); l.isHidden = true }
            scanTrack.backgroundColor = Theme.faint.withAlphaComponent(0.18).cgColor
            scanTrack.cornerRadius = 0.8
            scanGlow.colors = [Theme.accent.withAlphaComponent(0).cgColor, Theme.orangeLight.cgColor, Theme.accent.withAlphaComponent(0).cgColor]
            scanGlow.startPoint = CGPoint(x: 0, y: 0.5); scanGlow.endPoint = CGPoint(x: 1, y: 0.5)
            border.fillColor = nil
            border.lineWidth = 1.5
            border.strokeColor = Theme.amber.cgColor
            wash.cornerRadius = 6.5
            wash.anchorPoint = CGPoint(x: 0, y: 0.5)
        }
        let tx: CGFloat = 52
        // Layer coordinates are bottom-up even in a flipped view's layer, so place by bounds.
        let trackY = root.isGeometryFlipped ? 27.2 : bounds.height - 27.2 - 1.6
        scanTrack.frame = CGRect(x: tx, y: trackY, width: bounds.width - tx - 10, height: 1.6)
        scanGlow.frame = CGRect(x: tx - 46, y: trackY, width: 46, height: 1.6)
        border.frame = bounds
        border.path = CGPath(roundedRect: bounds.insetBy(dx: 0.75, dy: 0.75), cornerWidth: 6, cornerHeight: 6, transform: nil)
        wash.bounds = CGRect(x: 0, y: 0, width: bounds.width, height: bounds.height)
        wash.position = CGPoint(x: 0, y: bounds.midY)
        effectsKind = nil   // re-apply
    }

    private func applyEffects(_ k: ClaudeMonitor.Kind) {
        guard !Clock.isDemo, scanTrack.superlayer != nil, effectsKind != k else { return }
        effectsKind = k
        for l in [wash, scanTrack, scanGlow, border] { l.removeAllAnimations(); l.isHidden = true }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        switch k {
        case .working:
            scanTrack.isHidden = false; scanGlow.isHidden = false
            let a = CABasicAnimation(keyPath: "position.x")
            a.fromValue = scanTrack.frame.minX - 23
            a.toValue = scanTrack.frame.maxX + 23
            a.duration = 1.8
            a.repeatCount = .infinity
            scanGlow.add(a, forKey: "scan")
        case .attention:
            border.isHidden = false; wash.isHidden = false
            wash.backgroundColor = Theme.amber.withAlphaComponent(0.16).cgColor
            for l in [border, wash] {
                let p = CABasicAnimation(keyPath: "opacity")
                p.fromValue = 0.35; p.toValue = 1; p.duration = 0.65
                p.autoreverses = true; p.repeatCount = .infinity
                p.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
                l.add(p, forKey: "pulse")
            }
        case .done:
            wash.isHidden = false
            wash.backgroundColor = Theme.green.withAlphaComponent(0.38).cgColor
            let sweep = CABasicAnimation(keyPath: "bounds.size.width")
            sweep.fromValue = 0; sweep.toValue = bounds.width; sweep.duration = 0.45
            sweep.timingFunction = CAMediaTimingFunction(name: .easeOut)
            let fade = CABasicAnimation(keyPath: "opacity")
            fade.fromValue = 1; fade.toValue = 0.15; fade.beginTime = 0.45; fade.duration = 11
            let g = CAAnimationGroup()
            g.animations = [sweep, fade]; g.duration = 11.45; g.fillMode = .forwards; g.isRemovedOnCompletion = false
            wash.add(g, forKey: "done")
        case .idle:
            break
        }
        CATransaction.commit()
    }

    /// Clawd is pixel art: 12 redraws a second is all it needs. Text redraws only when it changes.
    override func animate(frame: Int) {
        let t = Clock.t()
        if Clock.isDemo || t - lastClawd >= 1.0 / 12 { lastClawd = t; clawdView.needsDisplay = true }
        let s = env.claude.summary(now: Clock.date())
        if s.kind != lastKind { lastKind = s.kind; kindChangedAt = t }
        applyEffects(s.kind)
        if let q = quip, t > q.1 { quip = nil }
        let text = s.title + s.subtitle + (quip?.0 ?? "")
        if Clock.isDemo || text != lastText { lastText = text; needsDisplay = true }
    }

    override func update() { needsDisplay = true }

    override func defaultTap(at p: NSPoint) {
        if p.x < 50 {
            let r = pokes.poke(env)
            tapMood = (r.mood, r.until)
            quip = (r.quip, r.until)
            needsDisplay = true
        } else if env.prefs.claudeTap == "jump" || env.app?.expand("claude") != true {
            SystemActions.activateOwner(of: env.claude.summary(now: Date()).focusPid)
        }
    }

    /// Hold: straight to the session that needs you (or the panel, if tapping already jumps).
    override func defaultHold() -> Bool {
        if env.prefs.claudeTap == "jump", env.app?.expand("claude") == true { return true }
        SystemActions.activateOwner(of: env.claude.summary(now: Date()).focusPid)
        return true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let t = Clock.t()
        let s = env.claude.summary(now: Clock.date())
        let since = t - kindChangedAt
        panel()
        let tx: CGFloat = 52

        if Clock.isDemo {   // previews/GIFs: draw the effects by hand (Core Animation isn't captured offscreen)
            switch s.kind {
            case .attention:
                let a = 0.35 + 0.35 * CGFloat(sin(t * 5) * 0.5 + 0.5)
                Theme.amber.withAlphaComponent(a * 0.22).setFill()
                NSBezierPath(roundedRect: bounds, xRadius: 6.5, yRadius: 6.5).fill()
                let b = NSBezierPath(roundedRect: bounds.insetBy(dx: 0.75, dy: 0.75), xRadius: 6, yRadius: 6)
                b.lineWidth = 1.5; Theme.amber.withAlphaComponent(a + 0.25).setStroke(); b.stroke()
            case .done:
                let fade = max(0.0, 1 - since / 12)
                ctx.saveGState()
                NSBezierPath(roundedRect: bounds, xRadius: 6.5, yRadius: 6.5).addClip()
                Theme.green.withAlphaComponent(CGFloat(0.12 + 0.26 * fade)).setFill()
                NSRect(x: 0, y: 0, width: bounds.width * CGFloat(min(1, since / 0.45)), height: 30).fill()
                ctx.restoreGState()
            case .working:
                let track = NSRect(x: tx, y: 27.2, width: bounds.width - tx - 10, height: 1.6)
                Theme.faint.withAlphaComponent(0.18).setFill()
                NSBezierPath(roundedRect: track, xRadius: 0.8, yRadius: 0.8).fill()
                let ph = CGFloat((t * 0.55).truncatingRemainder(dividingBy: 1))
                ctx.saveGState(); NSBezierPath(rect: track).addClip()
                NSGradient(colors: [Theme.accent.withAlphaComponent(0), Theme.orangeLight, Theme.accent.withAlphaComponent(0)])?
                    .draw(in: NSRect(x: track.minX - 46 + (track.width + 46) * ph, y: track.minY, width: 46, height: track.height), angle: 0)
                ctx.restoreGState()
            case .idle: break
            }
        }

        var mood: Clawd.Mood
        switch s.kind {
        case .attention: mood = .attention
        case .done: mood = s.celebrate ? .happy : .idle
        case .working: mood = .working
        case .idle:
            let lowBattery = (env.system.battery ?? 100) <= 15 && !env.system.onAC
            mood = s.sleepy ? .sleepy : (lowBattery ? .worried : .idle)
        }
        if let (m, until) = tapMood { if t < until { mood = m } else { tapMood = nil } }
        clawdView.clawd.mood = mood

        let (color, prefix): (NSColor, String) = {
            switch s.kind {
            case .attention: return (Theme.amber, "● ")
            case .done: return (Theme.green, "✓ ")
            case .working: return (Theme.cream, "")
            case .idle: return (Theme.text, "")
            }
        }()
        if let q = quip, t < q.1 {
            drawText(q.0, font: Theme.font(11.5, .semibold), color: Theme.cream,
                     in: NSRect(x: tx, y: 2.2, width: bounds.width - tx - 8, height: 15))
        } else {
            drawText(prefix + s.title, font: Theme.font(11.5, .semibold), color: color,
                     in: NSRect(x: tx, y: 2.2, width: bounds.width - tx - 8, height: 15))
        }
        drawText(s.subtitle, font: Theme.mono(9.5, .medium), color: Theme.dim,
                 in: NSRect(x: tx, y: 15.2, width: bounds.width - tx - 8, height: 13))
    }
}

// MARK: - Poking Clawd

/// What Clawd does when you tap him. Mostly random, but he notices what's going on:
/// music playing, late nights, mornings, charging, a nearly-full plan. Tap fast for secrets.
final class ClawdPokes {
    private var taps: [Double] = []
    private var last: Clawd.Mood?

    /// Returns the mood, how long it lasts and a little line for widgets that have room for text.
    func poke(_ env: Env) -> (mood: Clawd.Mood, until: Double, quip: String) {
        let t = Clock.t()
        taps = taps.filter { t - $0 < 2 } + [t]
        if taps.count >= 5 { taps = []; return (.party, t + 4.5, "🎉 secret party unlocked!") }
        if taps.count == 3 { return (.dizzy, t + 2.6, "whoa… the room is spinning") }
        let hour = Calendar.current.component(.hour, from: Clock.date())
        var pool: [(Clawd.Mood, String)] = [(.love, "hi friend ♥"), (.dance, "dance break!"), (.cool, "deal with it 😎"),
                                             (.wave, "hey there! 👋"), (.happy, "you're doing great")]
        if let tr = env.media.track, tr.playing {
            pool += [(.jam, "this one slaps ♪ \(tr.title)"), (.jam, "♪ vibing to \(tr.artist.isEmpty ? tr.title : tr.artist)")]
        }
        if hour < 5 { pool += [(.sleepy, "it's \(hour == 0 ? 12 : hour) AM… bed soon?")] }
        else if hour < 11 { pool += [(.coffee, "coffee first ☕"), (.coffee, "good morning!")] }
        if env.system.charging, let b = env.system.battery { pool.append((.charged, "charging up ⚡ \(b)%")) }
        if let p = Plan.status(env).five.pct, p >= 80 { pool.append((.worried, "5-hour limit at \(Int(p))%… pace yourself")) }
        if env.system.cpu > 0.8 { pool.append((.worried, "your Mac is sweating: CPU \(Int(env.system.cpu * 100))%")) }
        let choices = pool.filter { $0.0 != last }
        let pick = (choices.isEmpty ? pool : choices).randomElement()!
        last = pick.0
        return (pick.0, t + 2.8, pick.1)
    }
}

// MARK: - claude-avatar: just Clawd

final class ClawdWidget: Widget {
    override class var defaultWidth: CGFloat { 52 }
    override var wantsAnimation: Bool { true }
    private lazy var clawdView = ClawdView(frame: bounds)
    private var tapMood: (Clawd.Mood, Double)?

    override func setup() {
        clawdView.wantsLayer = true
        clawdView.autoresizingMask = [.width, .height]
        addSubview(clawdView)
    }

    private var last = 0.0
    override func animate(frame: Int) {
        guard Clock.isDemo || Clock.t() - last >= 1.0 / 12 else { return }
        last = Clock.t()
        let s = env.claude.summary(now: Clock.date())
        var mood: Clawd.Mood = {
            switch s.kind {
            case .attention: return .attention
            case .done: return s.celebrate ? .happy : .idle
            case .working: return .working
            case .idle: return s.sleepy ? .sleepy : .idle
            }
        }()
        if let (m, until) = tapMood { if Clock.t() < until { mood = m } else { tapMood = nil } }
        if let forced = config.string("mood"), let m = Self.moods[forced] { mood = m }   // e.g. "dance", "sleepy"
        if Clock.isDemo, let forced = Demo.mood, let m = Self.moods[forced] { mood = m }
        clawdView.clawd.mood = mood
        clawdView.needsDisplay = true
    }

    static let moods: [String: Clawd.Mood] = ["idle": .idle, "working": .working, "happy": .happy, "attention": .attention,
                                              "sleepy": .sleepy, "love": .love, "worried": .worried, "dance": .dance,
                                              "cool": .cool, "wave": .wave, "dizzy": .dizzy, "party": .party, "jam": .jam,
                                              "coffee": .coffee, "charged": .charged]
    private let pokes = ClawdPokes()
    override func defaultTap(at p: NSPoint) { let r = pokes.poke(env); tapMood = (r.mood, r.until) }
    override func defaultHold() -> Bool { SystemActions.activateOwner(of: env.claude.summary(now: Date()).focusPid); return true }
    override func draw(_ dirtyRect: NSRect) { if config.bool("panel") == true { panel() } }
}

// MARK: - claude-usage

final class ClaudeUsageWidget: Widget {
    override class var defaultWidth: CGFloat { 146 }
    enum Mode: Int { case today, fiveHours, week }
    private var mode = Mode.today

    override func setup() {
        switch config.string("mode") {
        case "5h": mode = .fiveHours
        case "week": mode = .week
        default: break
        }
    }

    /// Tap opens the full usage view; swipe flips between today / 5 hours / 7 days.
    override func defaultTap(at p: NSPoint) {
        env.usage.refresh()
        if env.app?.expand("usage") != true { swiped(-1) }
    }
    override func swiped(_ dx: CGFloat) {
        mode = Mode(rawValue: (mode.rawValue + (dx < 0 ? 1 : 2)) % 3) ?? .today
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        panel()
        let s = env.usage.snapshot
        let (bucket, bars, label, current): (UsageMonitor.Bucket, [Int64], String, Int) = {
            switch mode {
            case .today: return (s.today, s.todayHours, "TODAY", Calendar.current.component(.hour, from: Clock.date()))
            case .fiveHours: return (s.last5h, s.last5hHours, "LAST 5H", 4)
            case .week: return (s.week, s.weekDays, "7 DAYS", 6)
            }
        }()

        var x: CGFloat = 7
        let plan = Plan.status(env)
        let ring = env.prefs.usageRing
        let win = ring == "week" ? plan.week : (ring == "5h" ? plan.five : (mode == .week ? plan.week : plan.five))
        if let pct = win.pct {
            Ring.draw(center: NSPoint(x: x + 10.5, y: 15), radius: 9, value: pct / 100, color: Theme.load(pct / 100))
            drawText("\(Int(pct.rounded()))", font: Theme.mono(8, .bold), color: Theme.text,
                     in: NSRect(x: x, y: 9.5, width: 21, height: 11), align: .center)
            x += 26
        }

        let value = s.ready ? Fmt.tokens(bucket.tokens) : "…"
        let vf = Theme.mono(12.5, .semibold)
        drawText(value, font: vf, color: Theme.text, in: NSRect(x: x, y: 1.5, width: 70, height: 16))
        drawText("tok", font: Theme.font(8.5, .medium), color: Theme.dim,
                 in: NSRect(x: x + textWidth(value, font: vf) + 2.5, y: 5.2, width: 20, height: 11))
        let prompts = bucket.prompts >= 1000 ? String(format: "%.1fK", Double(bucket.prompts) / 1000) : "\(bucket.prompts)"
        drawText(s.ready ? (win.pct != nil && bucket.prompts >= 100 ? "\(prompts)⏎" : "\(label) \(prompts)⏎") : "scanning…", font: Theme.font(8.5, .medium), color: Theme.dim,
                 in: NSRect(x: x, y: 16.5, width: bounds.width - x - 52, height: 12))

        Sparkline.bars(bars, in: NSRect(x: bounds.width - 50, y: 5, width: 44, height: 20), highlight: current)
    }
}

// MARK: - claude-limits

/// Your Claude plan: exact numbers from Claude Code when it has reported them recently,
/// otherwise worked out locally (the 5-hour window from your activity, the % calibrated
/// from the times you actually hit your limit). Always shows something.
enum Plan {
    static func status(_ env: Env) -> (five: UsageMonitor.Window, week: UsageMonitor.Window) {
        var f = env.usage.snapshot.five, w = env.usage.snapshot.seven
        if let l = env.claude.limits, Date().timeIntervalSince(l.updated) < 6 * 3600 {
            if let p = l.fiveHour, let r = l.fiveHourReset, r > Date(), l.updated > (f.seen ?? .distantPast) {
                f.pct = p; f.approx = false; f.reset = r; f.active = true; f.seen = l.updated; f.source = "Claude Code"
            }
            if let p = l.sevenDay, let r = l.sevenDayReset, r > Date(), l.updated > (w.seen ?? .distantPast) {
                w.pct = p; w.approx = false; w.reset = r; w.active = true; w.seen = l.updated; w.source = "Claude Code"
            }
        }
        return (f, w)
    }

    /// "37%", "≈37%", or "1.2M" when there's no history to estimate from.
    static func label(_ win: UsageMonitor.Window) -> String {
        if let p = win.pct { return (win.approx ? "≈" : "") + "\(Int(p.rounded()))%" }
        return win.active ? Fmt.tokens(Int64(win.tokens)) : "0%"
    }
}

final class ClaudeLimitsWidget: Widget {
    override class var defaultWidth: CGFloat { 150 }
    override func defaultTap(at p: NSPoint) { env.usage.refresh(); env.app?.expand("usage") }

    override func draw(_ dirtyRect: NSRect) {
        panel()
        let (five, week) = Plan.status(env)
        row(y: 3, label: "5H", five, fresh: "fresh")
        row(y: 16, label: "WK", week, fresh: "—")
    }

    private func row(y: CGFloat, label: String, _ win: UsageMonitor.Window, fresh: String) {
        drawText(label, font: Theme.font(8, .bold), color: Theme.dim, in: NSRect(x: 7, y: y, width: 20, height: 11))
        let v = (win.pct ?? (win.active ? 0.05 : 0)) / 100
        Bar.draw(NSRect(x: 25, y: y + 3.5, width: bounds.width - 100, height: 4), value: win.pct == nil ? 0 : v, color: Theme.load(v))
        var txt = Plan.label(win)
        if !win.active && win.pct == nil { txt = env.usage.snapshot.ready ? fresh : "…" }
        if let r = win.reset, r > Date() {
            // No exact % for the week: say when it resets instead of a number that could mislead.
            txt = win.pct == nil && label == "WK" ? "resets " + Fmt.countdown(r.timeIntervalSinceNow)
                                                  : txt + " · " + Fmt.countdown(r.timeIntervalSinceNow)
        }
        drawText(txt, font: Theme.mono(8.5, .semibold), color: Theme.text,
                 in: NSRect(x: bounds.width - 72, y: y - 0.5, width: 67, height: 12), align: .right)
    }
}

// MARK: - claude-sessions

final class ClaudeSessionsWidget: Widget {
    override class var defaultWidth: CGFloat { 96 }
    override var wantsAnimation: Bool { true }
    override func animate(frame: Int) {   // dots only pulse while something is working or waiting
        guard frame % 3 == 0 else { return }
        if Clock.isDemo || env.claude.sessionStates.contains(where: { $0.1 == .working || $0.1 == .attention }) { needsDisplay = true }
    }
    /// Tap: every session on one view (what each is doing). Hold: jump to the one that needs you.
    override func defaultTap(at p: NSPoint) {
        if env.app?.expand("claude") != true { SystemActions.activateOwner(of: env.claude.summary(now: Date()).focusPid) }
    }
    override func defaultHold() -> Bool { SystemActions.activateOwner(of: env.claude.summary(now: Date()).focusPid); return true }

    override func draw(_ dirtyRect: NSRect) {
        panel()
        let states = env.claude.sessionStates
        let t = Clock.t()
        var x: CGFloat = 9
        for (i, (_, kind)) in states.prefix(8).enumerated() {
            let color: NSColor
            var r: CGFloat = 3
            switch kind {
            case .working: color = Theme.accent; r += 0.8 * CGFloat(sin(t * 5 + Double(i)))
            case .done: color = Theme.green
            case .attention: color = Theme.amber; r += 0.9 * CGFloat(sin(t * 9))
            case .idle: color = Theme.faint
            }
            color.setFill()
            NSBezierPath(ovalIn: NSRect(x: x + 3 - r, y: 9.5 - r, width: r * 2, height: r * 2)).fill()
            x += 9.5
        }
        let working = states.filter { $0.1 == .working }.count
        let label = states.isEmpty ? "no sessions" : (working > 0 ? "\(working) working" : "\(states.count) open")
        drawText(label, font: Theme.font(8.5, .medium), color: Theme.dim, in: NSRect(x: 7, y: 16.5, width: bounds.width - 12, height: 12))
    }
}

// MARK: - claude-app: Claude in general (chat), not just Claude Code

/// Opens the Claude desktop app (or claude.ai if it isn't installed). Hold for a fresh chat in the browser.
final class ClaudeAppWidget: IconButtonWidget {
    override class var defaultWidth: CGFloat { 96 }
    override var defaultLabel: String? { "Ask Claude" }
    override var customImage: NSImage? { Clawd.icon(height: 12) }

    override func defaultTap(at p: NSPoint) {
        if let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.anthropic.claudefordesktop") {
            NSWorkspace.shared.openApplication(at: url, configuration: .init())
        } else if let u = URL(string: "https://claude.ai/new") {
            NSWorkspace.shared.open(u)
        }
    }

    override func defaultHold() -> Bool { if let u = URL(string: "https://claude.ai/new") { NSWorkspace.shared.open(u) }; return true }
}

// MARK: - claude-new

final class ClaudeNewWidget: IconButtonWidget {
    override class var defaultWidth: CGFloat { 78 }
    override var defaultLabel: String? { "New" }
    override var customImage: NSImage? { Clawd.icon(height: 12) }

    override func defaultTap(at p: NSPoint) {
        let dir = ((config.string("dir") ?? "~") as NSString).expandingTildeInPath
        let cmd = config.string("command") ?? "claude"
        let app = config.string("app") ?? "Terminal"
        // Shell-quote the folder (spaces, apostrophes), then escape for the AppleScript string.
        let shell = "cd '" + dir.replacingOccurrences(of: "'", with: "'\\''") + "' && " + cmd
        let script = shell.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
        if app == "Terminal" || app == "iTerm" || app == "iTerm2" {
            let body = app == "Terminal" ? """
                tell application "Terminal"
                  activate
                  do script "\(script)"
                end tell
                """ : """
                tell application "iTerm"
                  activate
                  set w to (create window with default profile)
                  tell current session of w to write text "\(script)"
                end tell
                """
            DispatchQueue.global(qos: .userInitiated).async { MediaMonitor.osascript(body) }   // (and its permission prompt) can take a while
        } else {
            SystemActions.run("/usr/bin/open", ["-a", app, dir])
        }
    }
}

// MARK: - Shared drawing bits

enum Ring {
    static func draw(center: NSPoint, radius: CGFloat, value: Double, color: NSColor, width: CGFloat = 2.4) {
        let bg = NSBezierPath()
        bg.appendArc(withCenter: center, radius: radius, startAngle: 0, endAngle: 360)
        bg.lineWidth = width
        Theme.faint.withAlphaComponent(0.35).setStroke()
        bg.stroke()
        guard value > 0 else { return }
        let fg = NSBezierPath()
        fg.appendArc(withCenter: center, radius: radius, startAngle: -90, endAngle: -90 + 360 * CGFloat(min(1, value)), clockwise: false)
        fg.lineWidth = width
        fg.lineCapStyle = .round
        color.setStroke()
        fg.stroke()
    }
}

enum Bar {
    static func draw(_ r: NSRect, value: Double, color: NSColor) {
        Theme.faint.withAlphaComponent(0.3).setFill()
        NSBezierPath(roundedRect: r, xRadius: r.height / 2, yRadius: r.height / 2).fill()
        let f = NSRect(x: r.minX, y: r.minY, width: max(r.height, r.width * CGFloat(min(1, max(0, value)))), height: r.height)
        color.setFill()
        NSBezierPath(roundedRect: f, xRadius: r.height / 2, yRadius: r.height / 2).fill()
    }
}

enum Sparkline {
    static func bars(_ values: [Int64], in area: NSRect, highlight: Int?) {
        let maxV = max(1, values.max() ?? 1)
        let n = CGFloat(values.count)
        let gap: CGFloat = values.count > 10 ? 0.6 : 2
        let w = (area.width - gap * (n - 1)) / n
        for (i, v) in values.enumerated() {
            let h = max(1.2, CGFloat(Double(v) / Double(maxV)) * area.height)
            (i == highlight ? Theme.accent : Theme.faint).setFill()
            NSBezierPath(roundedRect: NSRect(x: area.minX + CGFloat(i) * (w + gap), y: area.maxY - h, width: w, height: h),
                         xRadius: min(1, w / 2), yRadius: min(1, w / 2)).fill()
        }
    }

    static func line(_ values: [Double], in r: NSRect, color: NSColor, maxValue: Double? = nil, fill: Bool = true) {
        guard values.count > 1 else { return }
        let m = maxValue ?? max(values.max() ?? 1, 0.0001)
        let step = r.width / CGFloat(values.count - 1)
        let path = NSBezierPath()
        for (i, v) in values.enumerated() {
            let p = NSPoint(x: r.minX + CGFloat(i) * step, y: r.maxY - CGFloat(min(1, v / m)) * r.height)
            i == 0 ? path.move(to: p) : path.line(to: p)
        }
        if fill {
            let area = path.copy() as! NSBezierPath
            area.line(to: NSPoint(x: r.maxX, y: r.maxY))
            area.line(to: NSPoint(x: r.minX, y: r.maxY))
            area.close()
            color.withAlphaComponent(0.22).setFill()
            area.fill()
        }
        path.lineWidth = 1.2
        path.lineJoinStyle = .round
        color.setStroke()
        path.stroke()
    }
}
