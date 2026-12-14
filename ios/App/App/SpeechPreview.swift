import Foundation

func joinedSpeech(_ first: String, _ second: String) -> String {
    if first.isEmpty { return second }
    if second.isEmpty { return first }
    return first + " " + second
}

/// Holds on to speech that a new partial or final hypothesis may omit after a pause.
struct SpeechPreview {
    private var earlier = ""
    private var latest = ""
    private var timing: Range<TimeInterval>?
    private var lastChange: TimeInterval = 0
    private var sawEmpty = false

    var text: String { joinedSpeech(earlier, latest) }

    mutating func update(_ next: String, timing nextTiming: Range<TimeInterval>?, now: TimeInterval) {
        let nextWords = Self.words(next)
        guard !nextWords.isEmpty else {
            sawEmpty = !latest.isEmpty
            return
        }

        let currentWords = Self.words(latest)
        let shared = zip(currentWords, nextWords).prefix(while: { $0.0 == $0.1 }).count
        let timedBoundary = timing.flatMap { prior in nextTiming.map { $0.lowerBound > prior.upperBound + 0.15 } } ?? false
        // Apple may also rebase the new phrase to zero, which makes time ranges overlap.
        let paused = !currentWords.isEmpty && (sawEmpty || now - lastChange >= 1.2)

        if !timedBoundary, containsEarlierSpeech(in: nextWords, latestWords: currentWords) {
            earlier = ""
        } else if timedBoundary {
            earlier = joinedSpeech(earlier, latest)
        } else if paused {
            let timeRebased = timing.flatMap { prior in nextTiming.map { $0.upperBound < prior.upperBound - 0.35 } } ?? false
            if nextWords.count < currentWords.count, shared == nextWords.count {
                // An incomplete restart must not replace a phrase already on screen.
                return
            }
            let shortest = min(currentWords.count, nextWords.count)
            let sameAudio = !sawEmpty && timing.flatMap { prior in
                nextTiming.map { abs($0.lowerBound - prior.lowerBound) <= 0.15 && abs($0.upperBound - prior.upperBound) <= 0.25 }
            } == true
            let sameEnding = shortest >= 3 && currentWords.suffix(2).elementsEqual(nextWords.suffix(2))
            if shared < shortest, timeRebased || (shared * 2 <= shortest && !(sameAudio && sameEnding)) {
                earlier = joinedSpeech(earlier, latest)
            }
        }
        if next != latest || timedBoundary { lastChange = now }
        latest = next
        timing = nextTiming
        sawEmpty = false
    }

    private func containsEarlierSpeech(in next: [Substring], latestWords: [Substring]) -> Bool {
        guard !earlier.isEmpty else { return false }
        let earlierWords = Self.words(earlier)
        guard Self.matchesPrefix(next, earlierWords, correctionMinimum: 4) else { return false }
        let continuation = next.dropFirst(earlierWords.count)
        return Self.matchesPrefix(continuation, latestWords, correctionMinimum: 3)
            || Self.matchesPrefix(continuation.dropFirst(), latestWords, correctionMinimum: 3)
    }

    private static func matchesPrefix(_ text: some Collection<Substring>, _ expected: [Substring], correctionMinimum: Int) -> Bool {
        guard text.count >= expected.count else { return false }
        let corrections = zip(text, expected).filter { $0.0 != $0.1 }.count
        return corrections == 0 || (corrections == 1 && expected.count >= correctionMinimum)
    }

    private static func words(_ text: String) -> [Substring] {
        text.lowercased().split { !$0.isLetter && !$0.isNumber && $0 != "'" && $0 != "’" }
    }
}
