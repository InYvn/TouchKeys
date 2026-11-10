import Cocoa

let LOG = "/tmp/direct_touch_test.log"
let FMT: DateFormatter = {
    let f = DateFormatter()
    f.dateFormat = "HH:mm:ss"
    return f
}()

func log(_ s: String) {
    let line = "[\(FMT.string(from: Date()))] \(s)\n"
    guard let data = line.data(using: .utf8) else { return }
    if let fh = FileHandle(forWritingAtPath: LOG) {
        fh.seekToEndOfFile()
        fh.write(data)
        fh.closeFile()
    } else {
        FileManager.default.createFile(atPath: LOG, contents: data)
    }
}

final class TestView: NSView {
    var dot: NSPoint? { didSet { needsDisplay = true } }
    var clickDot: NSPoint? { didSet { needsDisplay = true } }

    var targets: [NSPoint] = []

    override func draw(_ dirtyRect: NSRect) {
        NSColor.black.setFill()
        bounds.fill()
        // 5 个靶标
        NSColor.systemGreen.setStroke()
        for (i, t) in targets.enumerated() {
            let path = NSBezierPath()
            path.lineWidth = 3
            path.move(to: NSPoint(x: t.x - 30, y: t.y)); path.line(to: NSPoint(x: t.x + 30, y: t.y))
            path.move(to: NSPoint(x: t.x, y: t.y - 30)); path.line(to: NSPoint(x: t.x, y: t.y + 30))
            path.stroke()
            NSColor.systemGreen.setFill()
            NSBezierPath(ovalIn: NSRect(x: t.x - 5, y: t.y - 5, width: 10, height: 10)).fill()
            let label = "\(i + 1)" as NSString
            label.draw(at: NSPoint(x: t.x + 12, y: t.y + 12),
                       withAttributes: [.foregroundColor: NSColor.systemGreen, .font: NSFont.systemFont(ofSize: 20)])
        }
        if let p = dot {
            NSColor.systemGreen.setFill()
            NSBezierPath(ovalIn: NSRect(x: p.x - 14, y: p.y - 14, width: 28, height: 28)).fill()
        }
        if let p = clickDot {
            NSColor.systemBlue.setFill()
            NSBezierPath(ovalIn: NSRect(x: p.x - 8, y: p.y - 8, width: 16, height: 16)).fill()
        }
    }

    override var acceptsFirstResponder: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    override func mouseDown(with event: NSEvent) {
        let s = window?.convertPoint(toScreen: event.locationInWindow) ?? .zero
        clickDot = event.locationInWindow
        log("MOUSE down view=(\(Int(event.locationInWindow.x)),\(Int(event.locationInWindow.y))) screen=(\(Int(s.x)),\(Int(s.y)))")
    }
    override func mouseUp(with event: NSEvent) { log("MOUSE up") }

    override func touchesBegan(with event: NSEvent) {
        let ts = event.touches(matching: .touching, in: self)
        log("VIEW touchesBegan n=\(ts.count)")
        for t in ts {
            let p = t.location(in: self)
            dot = p
            let w = convert(p, to: nil)
            let s = window?.convertPoint(toScreen: w) ?? .zero
            log("VIEW touch view=(\(Int(p.x)),\(Int(p.y))) screen=(\(Int(s.x)),\(Int(s.y)))")
        }
    }
    override func touchesMoved(with event: NSEvent) {
        log("VIEW touchesMoved n=\(event.touches(matching: .moved, in: self).count)")
    }
    override func touchesEnded(with event: NSEvent) {
        log("VIEW touchesEnded n=\(event.touches(matching: .ended, in: self).count)")
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSGestureRecognizerDelegate {
    var window: NSWindow!
    var view: TestView!
    var counts: [Int: Int] = [:]

    func applicationDidFinishLaunching(_ note: Notification) {
        let screen = NSScreen.screens[0]
        let f = screen.visibleFrame
        let rect = NSRect(x: f.minX + 60, y: f.minY + 60, width: f.width - 120, height: f.height - 120)

        window = NSWindow(contentRect: rect,
                          styleMask: [.titled, .closable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "DIRECT TOUCH TEST — 请用手指触摸本窗口"
        view = TestView(frame: NSRect(origin: .zero, size: rect.size))
        view.wantsLayer = true
        view.layer?.backgroundColor = NSColor.black.cgColor
        window.contentView = view
        view.targets = [
            NSPoint(x: view.bounds.width * 0.12, y: view.bounds.height * 0.12),
            NSPoint(x: view.bounds.width * 0.88, y: view.bounds.height * 0.12),
            NSPoint(x: view.bounds.width * 0.50, y: view.bounds.height * 0.50),
            NSPoint(x: view.bounds.width * 0.12, y: view.bounds.height * 0.88),
            NSPoint(x: view.bounds.width * 0.88, y: view.bounds.height * 0.88),
        ]
        window.level = .floating
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(view)
        NSApp.activate(ignoringOtherApps: true)

        view.allowedTouchTypes = .direct

        let pan = NSPanGestureRecognizer(target: self, action: #selector(onPan(_:)))
        pan.allowedTouchTypes = .direct
        pan.buttonMask = 0          // 触摸不需要按键
        pan.delegate = self
        view.addGestureRecognizer(pan)

        log("=== 启动 ===")
        log("bundle: id=\(Bundle.main.bundleIdentifier ?? "nil") path=\(Bundle.main.bundlePath)")
        log("view.allowedTouchTypes=\(view.allowedTouchTypes.rawValue) pan=\(pan.allowedTouchTypes.rawValue)")

        let dtMask = NSEvent.EventTypeMask(rawValue: 1 << 37)
        NSEvent.addLocalMonitorForEvents(matching: [.leftMouseDown, .leftMouseUp, .leftMouseDragged,
                                                    .mouseMoved, .scrollWheel, dtMask]) { e in
            let t = Int(e.type.rawValue)
            self.counts[t, default: 0] += 1
            let c = self.counts[t]!
            if t == 37 || c <= 3 || c % 100 == 0 {
                var extra = ""
                if t == 37 {
                    extra = " touches=\(e.touches(matching: .began, in: self.view).count)"
                }
                log("EV\(t) n=\(c)\(extra)")
            }
            return e
        }

        Timer.scheduledTimer(withTimeInterval: 5.0, repeats: true) { _ in
            let front = NSWorkspace.shared.frontmostApplication?.localizedName ?? "nil"
            log("  [active] isKey=\(self.window.isKeyWindow) appActive=\(NSApp.isActive) frontmost=\(front)")
        }

        DispatchQueue.main.asyncAfter(deadline: .now() + 180) {
            log("=== 结束 ===")
            NSApp.terminate(nil)
        }
    }

    func gestureRecognizer(_ g: NSGestureRecognizer, shouldReceive touch: NSTouch) -> Bool {
        let p = touch.location(in: view)
        var best = 0; var bd = Double.greatestFiniteMagnitude
        for (i, t) in view.targets.enumerated() {
            let d = hypot(t.x - p.x, t.y - p.y)
            if d < bd { bd = d; best = i }
        }
        if !view.targets.isEmpty {
            let t = view.targets[best]
            log("TARGET #\(best + 1) target=(\(Int(t.x)),\(Int(t.y))) touch=(\(Int(p.x)),\(Int(p.y))) delta=(\(Int(p.x - t.x)),\(Int(p.y - t.y)))")
        }
        return true
    }

    @objc func onPan(_ g: NSPanGestureRecognizer) {
        let lp = g.location(in: view)
        view.dot = lp
        let wp = view.convert(lp, to: nil)
        let sp = window?.convertPoint(toScreen: wp) ?? .zero
        if g.state == .began && !view.targets.isEmpty {
            var best = 0; var bd = Double.greatestFiniteMagnitude
            for (i, t) in view.targets.enumerated() {
                let d = hypot(t.x - lp.x, t.y - lp.y)
                if d < bd { bd = d; best = i }
            }
            let t = view.targets[best]
            log("TARGET #\(best + 1) target=(\(Int(t.x)),\(Int(t.y))) touch=(\(Int(lp.x)),\(Int(lp.y))) delta=(\(Int(lp.x - t.x)),\(Int(lp.y - t.y)))")
        }
        let cur = NSEvent.mouseLocation
        log("PAN state=\(g.state.rawValue) screen=(\(Int(sp.x)),\(Int(sp.y))) cursor=(\(Int(cur.x)),\(Int(cur.y)))")
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
