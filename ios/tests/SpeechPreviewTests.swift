import Foundation

@main
struct SpeechPreviewTests {
    private typealias Callback = (time: TimeInterval, text: String, timing: Range<TimeInterval>?, caption: String)

    static func main() {
        check("long pause with reset timestamps and a shared first word", [
            (0, "I rearranged my work schedule", 0.1..<2.4, "I rearranged my work schedule"),
            (10, "I wanted to help the team", 0.0..<1.5, "I rearranged my work schedule I wanted to help the team"),
            (11, "I wanted to help the team finish", 0.0..<2.3, "I rearranged my work schedule I wanted to help the team finish")
        ])
        check("first callback after a pause without timestamps", [
            (0, "I rearranged my work schedule", nil, "I rearranged my work schedule"),
            (10, "I wanted to help the team", nil, "I rearranged my work schedule I wanted to help the team")
        ])
        check("the same multiword opener survives a shorter rebased result", [
            (0, "I want to finish the project", 0.2..<3.0, "I want to finish the project"),
            (10, "I want to switch teams", 0.0..<1.4, "I want to finish the project I want to switch teams")
        ])
        check("punctuation alone is not speech", [
            (0, "…", nil, ""),
            (0.4, "I left early", 0.1..<1.3, "I left early"),
            (6, ".", nil, "I left early")
        ])
        check("empty callbacks and a partial restart stub", [
            (0, "I rearranged my work schedule", 0.1..<2.4, "I rearranged my work schedule"),
            (6, "", nil, "I rearranged my work schedule"),
            (8, "", nil, "I rearranged my work schedule"),
            (9, "I", 0.0..<0.2, "I rearranged my work schedule"),
            (9.2, "I wanted to help", 0.0..<0.9, "I rearranged my work schedule I wanted to help")
        ])
        check("a late truncated result cannot replace the full caption", [
            (0, "I went home", nil, "I went home"),
            (8, "I went", nil, "I went home"),
            (8.2, "I went home to rest", nil, "I went home to rest")
        ])
        check("a corrected cumulative result replaces a provisional merge without duplication", [
            (0, "I rearranged my work schedule", 0.1..<2.4, "I rearranged my work schedule"),
            (10, "I wanted to help the team", 0.0..<1.5, "I rearranged my work schedule I wanted to help the team"),
            (10.5, "I changed my work schedule because I wanted to help the team.", 0.1..<8.5,
             "I changed my work schedule because I wanted to help the team.")
        ])
        check("ordinary partial correction", [
            (0, "I changed my words schedule", 0.1..<2.4, "I changed my words schedule"),
            (0.4, "I changed my work schedule", 0.1..<2.7, "I changed my work schedule")
        ])
        check("late correction covering the original speech does not repeat it", [
            (0, "I took the train home", 0.1..<2.2, "I took the train home"),
            (2, "I caught the last train home", 0.1..<2.3, "I caught the last train home")
        ])
        check("advancing timestamps distinguish separate speech", [
            (0, "I left early", 0.1..<1.3, "I left early"),
            (0.4, "to catch the train", 4.0..<5.1, "I left early to catch the train")
        ])
        check("the same word spoken twice stays repeated", [
            (0, "Yes", 0.1..<0.4, "Yes"),
            (10, "Yes", 8.0..<8.3, "Yes Yes")
        ])
        print("SpeechPreview regression checks passed.")
    }

    private static func check(_ scenario: String, _ callbacks: [Callback]) {
        var preview = SpeechPreview()
        for (index, callback) in callbacks.enumerated() {
            preview.update(callback.text, timing: callback.timing, now: callback.time)
            guard preview.text == callback.caption else {
                let message = "\(scenario), callback \(index + 1): expected \(callback.caption.debugDescription), got \(preview.text.debugDescription)\n"
                FileHandle.standardError.write(Data(message.utf8))
                exit(EXIT_FAILURE)
            }
        }
    }
}
