import SwiftUI
import AVKit

@main struct MarianaTV: App {
    var body: some Scene { WindowGroup { ListeningRoom() } }
}

private struct ListeningRoom: View {
    @State private var address = ""
    @State private var message = ""
    @State private var player = AVPlayer()
    @State private var showing = false
    @FocusState private var practiceFocused: Bool

    private func play(_ url: URL) {
        message = ""
        player.replaceCurrentItem(with: AVPlayerItem(url: url))
        showing = true
    }

    var body: some View {
        ZStack {
            LinearGradient(colors: [Color(red: 0.04, green: 0.12, blue: 0.21), .black],
                           startPoint: .topLeading, endPoint: .bottomTrailing).ignoresSafeArea()
            VStack(alignment: .leading, spacing: 38) {
                Label("Mariana", systemImage: "waveform").foregroundStyle(.mint).font(.headline)
                Text("Listening room").font(.largeTitle.bold())
                Text("Play the included duet or open a direct HTTPS stream.").foregroundStyle(.secondary)
                Button("Play the practice duet") {
                    if let url = Bundle.main.url(forResource: "practice-duet", withExtension: "wav") { play(url) }
                    else { message = "Practice audio unavailable." }
                }.focused($practiceFocused)
                TextField("HTTPS audio or video address", text: $address)
                    .autocorrectionDisabled()
                Button("Open stream") {
                    guard let url = URL(string: address.trimmingCharacters(in: .whitespacesAndNewlines)),
                          url.scheme?.lowercased() == "https", url.host != nil, url.user == nil, url.password == nil
                    else { message = "Enter an HTTPS media address without credentials."; return }
                    play(url)
                }
                Text(message).font(.caption).foregroundStyle(.orange)
            }.frame(maxWidth: 1080, alignment: .leading)
        }.preferredColorScheme(.dark).onAppear { practiceFocused = true }
        .fullScreenCover(isPresented: $showing) {
            VideoPlayer(player: player).ignoresSafeArea().onAppear { player.play() }
                .onDisappear { player.pause(); player.replaceCurrentItem(with: nil) }
                .onExitCommand { showing = false }
        }
    }
}
