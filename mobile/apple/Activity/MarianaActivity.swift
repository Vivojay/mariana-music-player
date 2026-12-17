import ActivityKit
import WidgetKit
import SwiftUI

@main struct MarianaActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: PlaybackActivity.self) { context in
            let item = context.state
            HStack(spacing: 14) {
                Image(systemName: item.playing ? "waveform" : "pause.fill").foregroundStyle(.mint).font(.title)
                VStack(alignment: .leading) {
                    Text(item.title).font(.headline).lineLimit(1)
                    Text(item.artist).font(.subheadline).lineLimit(1).foregroundStyle(.secondary)
                }
                Spacer()
                Text(context.isStale ? "Mariana" : item.playing ? "Playing" : "Paused").font(.caption)
            }.padding().activityBackgroundTint(Color.black.opacity(0.85)).foregroundStyle(.white)
        } dynamicIsland: { context in
            let item = context.state
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Label("Mariana", systemImage:"waveform").foregroundStyle(.mint)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    Text(item.playing ? "Playing" : "Paused").font(.caption)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    VStack(spacing: 4) {
                        Text(item.title).font(.headline).lineLimit(1)
                        Text(item.artist).foregroundStyle(.secondary).lineLimit(1)
                    }
                }
            } compactLeading: { Image(systemName: "waveform").foregroundStyle(.mint) }
            compactTrailing: { Image(systemName: item.playing ? "play.fill" : "pause.fill") }
            minimal: { Image(systemName: item.playing ? "waveform" : "pause.fill").foregroundStyle(.mint) }
            .keylineTint(.mint)
        }
    }
}
