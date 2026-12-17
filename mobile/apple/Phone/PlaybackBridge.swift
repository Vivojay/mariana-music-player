import ActivityKit
import WebKit

/// Publishes only the current track when the listener enables the Lock Screen switch.
@available(iOS 16.2, *)
@MainActor final class PlaybackBridge: NSObject, WKScriptMessageHandler {
    private var task: Task<Void, Never>?

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame,
              let index = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "web-player"),
              message.webView?.url?.standardizedFileURL == index.standardizedFileURL,
              let data = message.body as? [String:String], let state = data["state"],
              ["playing", "paused", "stop"].contains(state) else { return }
        let title = String((data["title"] ?? "Mariana").prefix(120))
        let artist = String((data["artist"] ?? "").prefix(80))
        let content = ActivityContent(state: PlaybackActivity.ContentState(
            title: title, artist: artist, playing: state == "playing"
        ), staleDate: Date().addingTimeInterval(3600))
        task?.cancel()
        task = Task {
            if state == "stop" {
                for activity in Activity<PlaybackActivity>.activities {
                    guard !Task.isCancelled else { return }
                    await activity.end(nil, dismissalPolicy: .immediate)
                }
                return
            }
            guard ActivityAuthorizationInfo().areActivitiesEnabled, !Task.isCancelled else { return }
            if let active = Activity<PlaybackActivity>.activities.first {
                await active.update(content)
            } else if state == "playing" {
                _ = try? Activity.request(attributes: PlaybackActivity(), content: content, pushType: nil)
            }
        }
    }
}
