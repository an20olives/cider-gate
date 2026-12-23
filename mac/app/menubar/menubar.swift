import AppKit

// CiderPress menu bar app: shows whether the bridge answers. The bridge runs from
// its own app (see build.sh), so rebuilding this one never touches the bridge's permissions.

// Same probe as doctor.sh: a healthy bridge refuses a request without a token (401).
let probe = """
ip=$(/sbin/ifconfig -a | awk '/inet 100\\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\\./ {print $2; exit}')
[ -n "$ip" ] && [ "$(curl -s -o /dev/null -m 5 -w '%{http_code}' -X POST "http://$ip:8765/mcp")" = 401 ]
"""

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    let status = NSMenuItem(title: "Checking bridge…", action: nil, keyEquivalent: "")

    func applicationDidFinishLaunching(_ note: Notification) {
        let glyph = Bundle.main.image(forResource: "glyph")
        glyph?.isTemplate = true
        glyph?.size = NSSize(width: 18, height: 18)
        item.button?.image = glyph

        let menu = NSMenu()
        menu.delegate = self
        menu.addItem(status)
        menu.addItem(.separator())
        menu.addItem(withTitle: "Open Approvals", action: #selector(openApprovals), keyEquivalent: "").target = self
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit Menu Bar Icon (Bridge Keeps Running)", action: #selector(NSApplication.terminate), keyEquivalent: "")
        item.menu = menu

        check()
        Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { [weak self] _ in self?.check() }
    }

    func menuWillOpen(_ menu: NSMenu) { check() }

    // Opening the app from Launchpad while it is already running shows the menu.
    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool {
        item.button?.performClick(nil)
        return false
    }

    func check() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/bash")
        p.arguments = ["-c", probe]
        p.terminationHandler = { p in
            let up = p.terminationStatus == 0
            // .common modes, so the title also updates while the menu is open
            RunLoop.main.perform(inModes: [.common]) { self.show(up) }
            CFRunLoopWakeUp(CFRunLoopGetMain())
        }
        do { try p.run() } catch { show(false) }
    }

    func show(_ up: Bool) {
        let text = up ? "Bridge is running" : "Bridge is not responding"
        status.title = text
        item.button?.appearsDisabled = !up
        item.button?.toolTip = "Cider Press: \(text)"
        item.button?.setAccessibilityLabel("Cider Press: \(text)")
    }

    @objc func openApprovals() {
        let file = NSHomeDirectory() + "/Library/Application Support/CiderPress/approval_origin"
        guard let origin = try? String(contentsOfFile: file, encoding: .utf8),
              let url = URL(string: origin.trimmingCharacters(in: .whitespacesAndNewlines)), url.scheme == "https"
        else { NSSound.beep(); return }
        NSWorkspace.shared.open(url)
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
