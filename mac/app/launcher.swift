import Foundation

// CiderPress launcher: exec's the bridge so this app bundle is the process macOS
// attributes Calendar/Reminders permission to. Repo path is baked in at build time.
let repo = Bundle.main.object(forInfoDictionaryKey: "CiderPressRepo") as? String ?? ""
guard !repo.isEmpty else {
    FileHandle.standardError.write(Data("CiderPress: CiderPressRepo missing from Info.plist\n".utf8))
    exit(78)
}
let uv = "/usr/local/bin/uv"
let args = [uv, "run", "--project", "\(repo)/mac/bridge", "cider-bridge"]
var env = ProcessInfo.processInfo.environment
env["PATH"] = "/Users/\(NSUserName())/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
let cArgs = args.map { strdup($0) } + [nil]
let cEnv = env.map { strdup("\($0.key)=\($0.value)") } + [nil]
execve(uv, cArgs, cEnv)
perror("CiderPress: execve failed")
exit(71)
