import AppKit

let projectRoot: URL = {
    var url = Bundle.main.executableURL ?? URL(fileURLWithPath: CommandLine.arguments[0])
    for _ in 0..<5 {
        url.deleteLastPathComponent()
    }
    return url
}()

let prefsURL = FileManager.default.homeDirectoryForCurrentUser
    .appendingPathComponent("Library/Application Support/homemuzik-setup.txt")

func loadPrefs() -> [String: String] {
    guard let text = try? String(contentsOf: prefsURL, encoding: .utf8) else { return [:] }
    var values: [String: String] = [:]
    for line in text.split(separator: "\n") {
        let parts = line.split(separator: "=", maxSplits: 1).map(String.init)
        if parts.count == 2 { values[parts[0]] = parts[1] }
    }
    return values
}

func savePrefs(_ values: [String: String]) {
    let folder = prefsURL.deletingLastPathComponent()
    try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let body = values.keys.sorted().map { "\($0)=\(values[$0] ?? "")" }.joined(separator: "\n") + "\n"
    try? body.write(to: prefsURL, atomically: true, encoding: .utf8)
    try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: prefsURL.path)
}

func matches(_ pattern: String, _ value: String) -> Bool {
    value.range(of: pattern, options: .regularExpression) != nil
}

final class SetupApp: NSObject, NSApplicationDelegate {
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 720, height: 760),
        styleMask: [.titled, .closable, .miniaturizable, .resizable],
        backing: .buffered,
        defer: false
    )
    let hostField = NSTextField()
    let sshPortField = NSTextField()
    let userField = NSTextField()
    let passwordField = NSSecureTextField()
    let adminField = NSTextField()
    let musicField = NSTextField()
    let musicLocalField = NSTextField()
    let terracePortField = NSTextField()
    let packagePopup = NSPopUpButton()
    let installButton = NSButton(title: "Install on this server", target: nil, action: nil)
    let stopButton = NSButton(title: "Stop", target: nil, action: nil)
    let logView = NSTextView()
    var task: Process?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let prefs = loadPrefs()
        buildWindow(prefs)
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        if ProcessInfo.processInfo.environment["HOMEMUZIK_SNAPSHOT"] == "1" {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { self.snapshot() }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func buildWindow(_ prefs: [String: String]) {
        window.title = "Terrace homeMuzik setup"
        window.minSize = NSSize(width: 640, height: 600)
        let content = NSView()
        window.contentView = content

        let title = NSTextField(labelWithString: "Terrace homeMuzik setup")
        title.font = .systemFont(ofSize: 20, weight: .semibold)
        let help = NSTextField(wrappingLabelWithString: "Choose the server's Linux packaging. This Mac signs in and installs Plex and Terrace. The remote page is for an iPad that can no longer be updated, and for old hardware whose browser cannot run the modern Plex site. If the music files cannot be copied, setup still finishes and this log says why.")
        help.preferredMaxLayoutWidth = 660

        configure(hostField, prefs["host"] ?? "")
        configure(sshPortField, prefs["ssh_port"] ?? "22")
        configure(userField, prefs["user"] ?? "")
        configure(passwordField, "")
        configure(adminField, prefs["admin"] ?? "")
        configure(musicField, prefs["music"] ?? "/srv/homemuzik/music")
        configure(musicLocalField, prefs["music_local"] ?? "")
        configure(terracePortField, prefs["terrace_port"] ?? "8787")
        packagePopup.removeAllItems()
        packagePopup.addItems(withTitles: [
            "Ubuntu or Debian",
            "Fedora, RHEL, or Rocky",
            "Other Linux",
        ])
        let packageIndex = ["deb": 0, "rpm": 1, "other": 2][prefs["package"] ?? "deb"] ?? 0
        packagePopup.selectItem(at: packageIndex)
        packagePopup.translatesAutoresizingMaskIntoConstraints = false

        let form = NSStackView(views: [
            row("Server IP", hostField),
            row("SSH port", sshPortField),
            row("Username", userField),
            row("Password", passwordField),
            row("Music account", adminField),
            row("Server music path", musicField),
            row("Local music path", musicLocalField),
            row("Terrace port", terracePortField),
            row("Linux package", packagePopup),
        ])
        form.orientation = .vertical
        form.alignment = .leading
        form.spacing = 8
        for line in form.arrangedSubviews {
            line.widthAnchor.constraint(equalTo: form.widthAnchor).isActive = true
        }

        installButton.bezelStyle = .rounded
        installButton.target = self
        installButton.action = #selector(startInstall)
        installButton.keyEquivalent = "\r"
        stopButton.bezelStyle = .rounded
        stopButton.target = self
        stopButton.action = #selector(stopInstall)
        stopButton.isEnabled = false
        let buttons = NSStackView(views: [installButton, stopButton])
        buttons.orientation = .horizontal
        buttons.spacing = 8

        logView.isEditable = false
        logView.isSelectable = true
        logView.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
        logView.drawsBackground = true
        logView.backgroundColor = .textBackgroundColor
        logView.textContainerInset = NSSize(width: 6, height: 6)
        logView.isVerticallyResizable = true
        logView.isHorizontallyResizable = false
        logView.autoresizingMask = [.width]
        logView.textContainer?.widthTracksTextView = true
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        scroll.documentView = logView
        scroll.heightAnchor.constraint(greaterThanOrEqualToConstant: 180).isActive = true

        let stack = NSStackView(views: [title, help, form, buttons, scroll])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 10
        stack.edgeInsets = NSEdgeInsets(top: 18, left: 18, bottom: 18, right: 18)
        stack.translatesAutoresizingMaskIntoConstraints = false
        help.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        form.setContentHuggingPriority(.defaultHigh, for: .vertical)
        scroll.setContentHuggingPriority(.defaultLow, for: .vertical)
        content.wantsLayer = true
        content.layer?.backgroundColor = NSColor.windowBackgroundColor.cgColor
        content.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            stack.topAnchor.constraint(equalTo: content.topAnchor),
            stack.bottomAnchor.constraint(equalTo: content.bottomAnchor),
            help.widthAnchor.constraint(lessThanOrEqualTo: stack.widthAnchor, constant: -36),
            form.widthAnchor.constraint(equalTo: stack.widthAnchor, constant: -36),
            scroll.widthAnchor.constraint(equalTo: stack.widthAnchor, constant: -36),
        ])
    }

    func row(_ title: String, _ field: NSView) -> NSStackView {
        let label = NSTextField(labelWithString: title)
        label.font = .systemFont(ofSize: 13, weight: .medium)
        label.textColor = .labelColor
        label.alignment = .right
        label.setContentHuggingPriority(.required, for: .horizontal)
        label.widthAnchor.constraint(equalToConstant: 135).isActive = true
        field.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let line = NSStackView(views: [label, field])
        line.orientation = .horizontal
        line.alignment = .centerY
        line.spacing = 12
        field.widthAnchor.constraint(greaterThanOrEqualToConstant: 320).isActive = true
        return line
    }

    func configure(_ field: NSTextField, _ value: String) {
        field.stringValue = value
        field.font = .systemFont(ofSize: 13)
        field.isBezeled = true
        field.bezelStyle = .roundedBezel
        field.translatesAutoresizingMaskIntoConstraints = false
    }

    func append(_ text: String) {
        let next = text + "\n"
        logView.textStorage?.append(NSAttributedString(string: next, attributes: [
            .font: NSFont.monospacedSystemFont(ofSize: 12, weight: .regular),
            .foregroundColor: NSColor.labelColor,
        ]))
        logView.scrollToEndOfDocument(nil)
    }

    func alert(_ message: String) {
        let box = NSAlert()
        box.messageText = "Terrace homeMuzik setup"
        box.informativeText = message
        box.runModal()
    }

    func formValues() -> [String: String]? {
        let host = hostField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        let user = userField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        let password = passwordField.stringValue
        var admin = adminField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        if admin.isEmpty { admin = user }
        let music = musicField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        let folder = music.isEmpty ? "/srv/homemuzik/music" : music
        let musicLocal = musicLocalField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let sshPort = Int(sshPortField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)),
              let terracePort = Int(terracePortField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)),
              (1...65535).contains(sshPort), (1...65535).contains(terracePort) else {
            alert("Ports must be numbers from 1 to 65535.")
            return nil
        }
        guard matches("^[A-Za-z0-9][A-Za-z0-9._-]{0,252}$", host) else {
            alert("Enter the server IP or host name.")
            return nil
        }
        guard matches("^[A-Za-z_][A-Za-z0-9._-]{0,31}$", user) else {
            alert("Enter the sign-in username.")
            return nil
        }
        guard !password.isEmpty else {
            alert("Enter the password for SSH and sudo.")
            return nil
        }
        guard matches("^[A-Za-z_][A-Za-z0-9._-]{0,31}$", admin), admin != "root" else {
            alert("Enter a music account that is not root.")
            return nil
        }
        let selected = packagePopup.indexOfSelectedItem
        let package = ["deb", "rpm", "other"][(0...2).contains(selected) ? selected : 0]
        return [
            "host": host,
            "ssh_port": String(sshPort),
            "user": user,
            "password": password,
            "admin": admin,
            "music": folder,
            "music_local": musicLocal,
            "terrace_port": String(terracePort),
            "package": package,
        ]
    }

    @objc func startInstall() {
        guard var values = formValues() else { return }
        let password = values["password"] ?? ""
        savePrefs([
            "host": values["host"] ?? "",
            "ssh_port": values["ssh_port"] ?? "22",
            "user": values["user"] ?? "",
            "admin": values["admin"] ?? "",
            "music": values["music"] ?? "",
            "music_local": values["music_local"] ?? "",
            "terrace_port": values["terrace_port"] ?? "8787",
            "package": values["package"] ?? "deb",
        ])
        passwordField.stringValue = ""
        installButton.isEnabled = false
        stopButton.isEnabled = true
        append("Starting setup for \(values["host"] ?? "").")

        let script = projectRoot.appendingPathComponent("install/setup-wizard.py")
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = [script.path, "--install"]
        let input = Pipe()
        let output = Pipe()
        proc.standardInput = input
        proc.standardOutput = output
        proc.standardError = output
        output.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            guard !data.isEmpty, let text = String(data: data, encoding: .utf8) else { return }
            let clean = password.isEmpty ? text : text.replacingOccurrences(of: password, with: "********")
            DispatchQueue.main.async { self.append(clean.trimmingCharacters(in: .newlines)) }
        }
        proc.terminationHandler = { finished in
            output.fileHandleForReading.readabilityHandler = nil
            DispatchQueue.main.async {
                self.task = nil
                self.installButton.isEnabled = true
                self.stopButton.isEnabled = false
                if finished.terminationStatus != 0 {
                    self.append("Setup stopped.")
                }
            }
        }
        do {
            try proc.run()
        } catch {
            append("Could not start the installer.")
            installButton.isEnabled = true
            stopButton.isEnabled = false
            return
        }
        task = proc
        let body = (try? JSONSerialization.data(withJSONObject: values)) ?? Data()
        values["password"] = ""
        input.fileHandleForWriting.write(body)
        input.fileHandleForWriting.closeFile()
    }

    @objc func stopInstall() {
        guard let task, task.isRunning else { return }
        task.terminate()
        append("Stopping.")
    }

    func snapshot() {
        guard let view = window.contentView else { return }
        view.layoutSubtreeIfNeeded()
        let bounds = view.bounds
        guard let rep = view.bitmapImageRepForCachingDisplay(in: bounds) else { return }
        view.cacheDisplay(in: bounds, to: rep)
        if let data = rep.representation(using: .png, properties: [:]) {
            try? data.write(to: URL(fileURLWithPath: "/tmp/homemuzik-wizard.png"))
        }
    }
}

let app = NSApplication.shared
let delegate = SetupApp()
app.setActivationPolicy(.regular)
app.delegate = delegate
app.run()