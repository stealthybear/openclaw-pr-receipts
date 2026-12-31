#!/usr/bin/env python3
"""add-recorder.py CHECKOUT: make the iPhone app's own debug probe also record every paragraph and the loading view,
and draw its clock into the picture.
The probe knows rows only; score.py follows the texts, as it does on the web and on Android. Debug builds only, never push.
Each change has to find its place exactly once: when upstream moved the code, this stops instead of recording half."""

import pathlib
import sys

CHANGES = {
    "ChatBehaviorProbe.swift": [
        ("    case composer\n", "    case composer\n    case loading\n"),
        ('        case .composer: "composer"\n', '        case .composer: "composer"\n        case .loading: "loading"\n'),
        (
            "#if DEBUG && os(iOS)\n@MainActor\nprivate final class ChatBehaviorRecorder",
            """/// ux-audit: one piece of text, wherever it is drawn. A redrawn piece gets a new id; its words say which text it is.
struct ChatBehaviorProbeText: ViewModifier {
    let words: String
    @State private var id = UUID().uuidString

    func body(content: Content) -> some View {
        #if DEBUG && os(iOS)
        if let recorder = ChatBehaviorRecorder.shared {
            let key = "text/\\(self.id)"
            content
                .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { recorder.update(key, $0) }
                .onAppear {
                    recorder.event(["e": "text", "k": key, "v": self.words])
                    recorder.mount(key)
                }
                .onChange(of: self.words) { _, words in recorder.event(["e": "text", "k": key, "v": words]) }
                .onDisappear { recorder.unmount(key) }
        } else {
            content
        }
        #else
        content
        #endif
    }
}

#if DEBUG && os(iOS)
@MainActor
private final class ChatBehaviorRecorder""",
        ),
        (
            "        let now = link.timestamp\n",
            "        let now = link.timestamp\n        self.showClock(Int(now * 1000 + self.clockOffsetMs) / 50)\n",
        ),
        (
            "    private func append(_ line: [String: Any]) {",
            """    /// ux-audit: the log's clock, drawn as a barcode above the chat, 20 times a second. The simulator's screen
    /// recorder gives its pictures wrong times (up to 6 s off per minute); film_times.py reads them from here.
    private let clock = (0..<20).map { cell in
        let layer = CALayer()
        layer.frame = CGRect(x: 16 + 6 * cell, y: 54, width: 6, height: 6)
        layer.zPosition = 10000
        return layer
    }

    private var clockShows = -1

    private func showClock(_ now: Int) {
        guard now != self.clockShows else { return }
        self.clockShows = now
        let window = UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow }.first
        guard let window else { return }
        let value = now & 0xFFFF
        let bits = [1, 0] + (0..<16).map { (value >> (15 - $0)) & 1 }
        let check = value.nonzeroBitCount & 3
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        for (layer, bit) in zip(self.clock, bits + [check >> 1, check & 1]) {
            if layer.superlayer !== window.layer { window.layer.addSublayer(layer) }
            layer.backgroundColor = (bit == 1 ? UIColor.white : UIColor.black).cgColor
        }
        CATransaction.commit()
    }

    private func append(_ line: [String: Any]) {""",
        ),
    ],
    "ChatMarkdownRenderer.swift": [
        (
            """                #endif
                .modifier(ChatInlineMathAccessibilityModifier(label: prose.inlineAccessibilityText))
""",
            """                #endif
                .modifier(ChatInlineMathAccessibilityModifier(label: prose.inlineAccessibilityText))
                .modifier(ChatBehaviorProbeText(
                    words: prose.inlineAccessibilityText ?? String(prose.attributed.characters)))
""",
        ),
        (
            "                .accessibilityAddTraits(.isHeader)\n        case let .image(item):",
            """                .accessibilityAddTraits(.isHeader)
                .modifier(ChatBehaviorProbeText(
                    words: prose.inlineAccessibilityText ?? String(prose.attributed.characters)))
        case let .image(item):""",
        ),
        (
            "            ChatCodeBlockView(block: code, context: self.context, typography: self.typography)\n"
            "                .chatCodeOffset(codeOffset)\n",
            "            ChatCodeBlockView(block: code, context: self.context, typography: self.typography)\n"
            "                .chatCodeOffset(codeOffset)\n"
            "                .modifier(ChatBehaviorProbeText(words: code.code))\n",
        ),
    ],
    "ChatMarkdownBlockViews.swift": [
        (
            "            self.codeBlockView(code)\n",
            "            self.codeBlockView(code).modifier(ChatBehaviorProbeText(words: code.code))\n",
        ),
    ],
    "ChatTranscriptSkeleton.swift": [
        (
            "            .clipped()\n        #else",
            "            .clipped()\n            .chatBehaviorProbe(.loading)\n        #else",
        ),
    ],
}  # fmt: skip


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = pathlib.Path(sys.argv[1]) / "apps/shared/OpenClawKit/Sources/OpenClawChatUI"
    done = {}
    for name, changes in CHANGES.items():
        text = (root / name).read_text()
        if "ChatBehaviorProbeText" in text or "probe(.loading)" in text:
            sys.exit(f"{name}: the recorder is in there already")
        for old, new in changes:
            if (n := text.count(old)) != 1:
                sys.exit(f"{name}: found {n} places instead of 1 for: {old.strip()[:120]}")
            text = text.replace(old, new)
        done[root / name] = text
    for path, text in done.items():
        path.write_text(text)
    print(f"recorder added to {len(done)} files")


if __name__ == "__main__":
    main()
