import AVFoundation
import Capacitor
import Speech
import UIKit

/// One microphone tap feeds both the saved file and strictly on-device speech recognition.
private final class SpeechRecordingSink {
    private let lock = NSLock()
    private let converter: AVAudioConverter
    private var converted: AVAudioPCMBuffer?
    private var file: AVAudioFile?
    private var speechRequest: SFSpeechAudioBufferRecognitionRequest?
    private var writtenFrames: AVAudioFramePosition = 0

    init(file: AVAudioFile, converter: AVAudioConverter) {
        self.file = file
        self.converter = converter
    }

    func append(_ buffer: AVAudioPCMBuffer) {
        lock.lock()
        defer { lock.unlock() }
        guard let file else { return }
        do {
            let ratio = converter.outputFormat.sampleRate / buffer.format.sampleRate
            let frames = AVAudioFrameCount(ceil(Double(buffer.frameLength) * ratio)) + 64
            if (converted?.frameCapacity ?? 0) < frames {
                converted = AVAudioPCMBuffer(pcmFormat: converter.outputFormat, frameCapacity: frames)
            }
            guard let output = converted else { throw SpeechAudioError.conversionFailed }
            var providedInput = false
            try convert(to: output, file: file) { _, inputStatus in
                guard !providedInput else {
                    inputStatus.pointee = .noDataNow
                    return nil
                }
                providedInput = true
                inputStatus.pointee = .haveData
                return buffer
            }
            speechRequest?.append(buffer)
        } catch {
            // Keep the audio written so far. Its transcript must go through the same fallback as the audio.
            self.file = nil
            speechRequest?.endAudio()
            speechRequest = nil
        }
    }

    @discardableResult
    func setSpeechRequest(_ request: SFSpeechAudioBufferRecognitionRequest?) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        speechRequest?.endAudio()
        speechRequest = file == nil ? nil : request
        return speechRequest != nil
    }

    private func convert(to output: AVAudioPCMBuffer, file: AVAudioFile, input: @escaping AVAudioConverterInputBlock) throws {
        output.frameLength = 0
        var error: NSError?
        let status = converter.convert(to: output, error: &error, withInputFrom: input)
        guard status != .error else { throw SpeechAudioError.conversionFailed }
        if output.frameLength > 0 {
            try file.write(from: output)
            writtenFrames += AVAudioFramePosition(output.frameLength)
        }
    }

    func close() -> (hasAudio: Bool, fileWasOpen: Bool) {
        lock.lock()
        defer { lock.unlock() }
        var fileWasOpen = file != nil
        if let file, let output = converted {
            do {
                try convert(to: output, file: file) { _, inputStatus in
                    inputStatus.pointee = .endOfStream
                    return nil
                }
            } catch {
                fileWasOpen = false
            }
        }
        file = nil
        speechRequest?.endAudio()
        speechRequest = nil
        return (writtenFrames > 0, fileWasOpen)
    }
}

private enum SpeechAudioError: Error {
    case conversionFailed
}

private func joinedSpeech(_ first: String, _ second: String) -> String {
    if first.isEmpty { return second }
    if second.isEmpty { return first }
    return first + " " + second
}

/// Earlier speech can disappear from a legacy recognizer's partial results after silence.
private struct SpeechPreview {
    private var earlier = ""
    private var latest = ""
    private var timing: Range<TimeInterval>?
    private var lastChange: TimeInterval = 0
    private var sawEmpty = false

    var text: String { joinedSpeech(earlier, latest) }
    var hasUnconfirmedPrefix: Bool { !earlier.isEmpty }

    mutating func update(_ next: String, timing nextTiming: Range<TimeInterval>?, now: TimeInterval, final: Bool) {
        guard !next.isEmpty else {
            sawEmpty = !latest.isEmpty
            return
        }

        let timingBoundary = timing.flatMap { prior in nextTiming.map { $0.lowerBound > prior.upperBound + 0.15 } }
        if final, timingBoundary != true, !earlier.isEmpty,
           Self.words(next).starts(with: Self.words(text)) {
            // Some final results include the full text again after transient partial resets.
            earlier = ""
        } else if timingBoundary == true || startsNewPreview(next, now: now, final: final, hasTiming: timingBoundary != nil) {
            // An inferred boundary is suitable for a caption only. The complete audio can be re-transcribed.
            earlier = joinedSpeech(earlier, latest)
        }
        if next != latest { lastChange = now }
        latest = next
        timing = nextTiming
        sawEmpty = false
    }

    private func startsNewPreview(_ next: String, now: TimeInterval, final: Bool, hasTiming: Bool) -> Bool {
        guard !latest.isEmpty, sawEmpty || (!final && !hasTiming && now - lastChange >= 1.2) else { return false }
        let previousWords = Self.words(latest)
        let nextWords = Self.words(next)
        let shared = zip(previousWords, nextWords).prefix(while: { $0.0 == $0.1 }).count
        let shortest = min(previousWords.count, nextWords.count)
        return shared == 0 || (sawEmpty && shared < shortest && shared * 2 <= shortest)
    }

    private static func words(_ text: String) -> [Substring] {
        text.lowercased().split { !$0.isLetter && !$0.isNumber && $0 != "'" && $0 != "’" }
    }
}

private struct SpeechTranscript {
    private static let minimumConfidence: Float = 0.60
    private static let maximumRangeCount = 512

    private(set) var text = ""
    private(set) var uncertainRanges: [NSRange] = []
    private var scoreCount = 0
    private var segmentCount = 0
    private var scoreSum = 0.0

    var confidence: Double? {
        guard scoreCount > 0, scoreCount >= segmentCount - scoreCount else { return nil }
        return Double(Float(scoreSum / Double(scoreCount)))
    }

    var uncertain: Bool { confidence.map { $0 < Double(Self.minimumConfidence) } ?? true }

    mutating func appendPreview(_ snippet: String) {
        text = joinedSpeech(text, snippet)
    }

    mutating func append(_ transcription: SFTranscription, text snippet: String) {
        let formatted = transcription.formattedString
        // Apple ranges refer to the original UTF-16 string before whitespace trimming.
        let textStart = (formatted as NSString).rangeOfCharacter(from: .whitespacesAndNewlines.inverted).location
        let textLength = snippet.utf16.count
        let offset = text.isEmpty ? 0 : text.utf16.count + 1
        let segments = transcription.segments
        // A final part without segments still contributes unknown evidence to the merged take.
        segmentCount += segments.isEmpty ? max(1, snippet.split(whereSeparator: \.isWhitespace).count) : segments.count
        for segment in segments {
            let score = segment.confidence
            // A score of zero indicates no recognition for this segment.
            let hasScore = score.isFinite && score > 0 && score <= 1
            if hasScore {
                scoreCount += 1
                scoreSum += Double(score)
            }
            if uncertainRanges.count < Self.maximumRangeCount, (!hasScore || score < Self.minimumConfidence),
               let range = Self.displayRange(for: segment, in: snippet, start: textStart, length: textLength) {
                uncertainRanges.append(NSRange(location: offset + range.location, length: range.length))
            }
        }
        text = joinedSpeech(text, snippet)
    }

    private static func displayRange(for segment: SFTranscriptionSegment, in text: String, start: Int, length: Int) -> NSRange? {
        let original = segment.substringRange
        guard original.location != NSNotFound, original.location >= start, original.length > 0 else { return nil }
        let location = original.location - start
        guard location < length, original.length <= length - location else { return nil }
        let adjusted = NSRange(location: location, length: original.length)
        guard let range = Range(adjusted, in: text),
              text[range].caseInsensitiveCompare(segment.substring) == .orderedSame else { return nil }
        return adjusted
    }
}

private final class SpeechRecording {
    let id: String
    let url = FileManager.default.temporaryDirectory.appendingPathComponent("ownwords-\(UUID().uuidString).wav")
    var startCall: CAPPluginCall?
    var stopCall: CAPPluginCall?
    var engine: AVAudioEngine?
    var sink: SpeechRecordingSink?
    var restoreAudioSession: (() -> Void)?
    var recognizer: SFSpeechRecognizer?
    var task: SFSpeechRecognitionTask?
    var generation = 0
    var recognitionDone = true
    var recognitionIncomplete = false
    var hasAudio = false
    var transcript = SpeechTranscript()
    var preview = SpeechPreview()
    var lastCaption = ""
    var timeLimit: DispatchWorkItem?
    var finalDeadline: DispatchWorkItem?
    var cleanupDeadline: DispatchWorkItem?

    init(id: String, startCall: CAPPluginCall) {
        self.id = id
        self.startCall = startCall
    }

    func releaseMicrophone() {
        if let engine {
            engine.stop()
            engine.inputNode.removeTap(onBus: 0)
            self.engine = nil
        }
        if let sink {
            let result = sink.close()
            hasAudio = result.hasAudio
            if !result.fileWasOpen {
                recognitionDone = true
                recognitionIncomplete = true
            }
            self.sink = nil
        }
        restoreAudioSession?()
        restoreAudioSession = nil
    }

    func dispose() {
        timeLimit?.cancel()
        finalDeadline?.cancel()
        cleanupDeadline?.cancel()
        releaseMicrophone()
        task?.cancel()
        task = nil
        recognizer = nil
        try? FileManager.default.removeItem(at: url)
    }
}

@objc(OwnWordsSpeechPlugin)
final class OwnWordsSpeechPlugin: CAPPlugin, CAPBridgedPlugin {
    let identifier = "OwnWordsSpeechPlugin"
    let jsName = "OwnWordsSpeech"
    let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "start", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "stop", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "cancel", returnType: CAPPluginReturnPromise)
    ]

    // Permission callbacks and recognition callbacks hand off to main before changing this state.
    private var current: SpeechRecording?
    private var observers: [NSObjectProtocol] = []

    override func load() {
        let center = NotificationCenter.default
        observers.append(center.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) { [weak self] _ in
            self?.interrupt()
        })
        observers.append(center.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: .main) { [weak self] notification in
            guard let type = notification.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt,
                  type == AVAudioSession.InterruptionType.began.rawValue else { return }
            self?.interrupt()
        })
        observers.append(center.addObserver(forName: AVAudioSession.routeChangeNotification, object: nil, queue: .main) { [weak self] notification in
            guard let reason = notification.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt,
                  reason == AVAudioSession.RouteChangeReason.oldDeviceUnavailable.rawValue else { return }
            self?.interrupt()
        })
    }

    deinit {
        observers.forEach(NotificationCenter.default.removeObserver)
        current?.dispose()
    }

    @objc func start(_ call: CAPPluginCall) {
        DispatchQueue.main.async { [weak self] in self?.prepare(call) }
    }

    @objc func stop(_ call: CAPPluginCall) {
        DispatchQueue.main.async { [weak self] in self?.finish(call) }
    }

    @objc func cancel(_ call: CAPPluginCall) {
        DispatchQueue.main.async { [weak self] in
            if let self, let recording = self.current, recording.id == call.getString("sessionId") {
                self.current = nil
                recording.startCall?.reject("录音已取消。")
                recording.stopCall?.reject("录音已取消。")
                recording.dispose()
            }
            call.resolve()
        }
    }

    private func prepare(_ call: CAPPluginCall) {
        guard let id = call.getString("sessionId"), !id.isEmpty, id.utf8.count <= 100 else {
            call.reject("录音编号无效。")
            return
        }
        guard current == nil else {
            call.reject("已有录音正在处理。")
            return
        }
        let recording = SpeechRecording(id: id, startCall: call)
        current = recording
        let microphonePermission: (Bool) -> Void = { [weak self, weak recording] allowed in
            DispatchQueue.main.async {
                guard let self, let recording, self.current === recording else { return }
                guard allowed else {
                    self.failStart(recording, message: "请在 iPhone 设置中允许有词使用麦克风。")
                    return
                }
                self.prepareSpeech(for: recording)
            }
        }
        if #available(iOS 17, *) {
            AVAudioApplication.requestRecordPermission(completionHandler: microphonePermission)
        } else {
            AVAudioSession.sharedInstance().requestRecordPermission(microphonePermission)
        }
    }

    private func prepareSpeech(for recording: SpeechRecording) {
        let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
        guard let recognizer, recognizer.supportsOnDeviceRecognition else {
            begin(recording, recognizer: nil)
            return
        }
        switch SFSpeechRecognizer.authorizationStatus() {
        case .authorized:
            begin(recording, recognizer: recognizer.isAvailable ? recognizer : nil)
        case .notDetermined:
            SFSpeechRecognizer.requestAuthorization { [weak self, weak recording] status in
                DispatchQueue.main.async {
                    guard let self, let recording, self.current === recording else { return }
                    self.begin(recording, recognizer: status == .authorized && recognizer.isAvailable ? recognizer : nil)
                }
            }
        default:
            begin(recording, recognizer: nil)
        }
    }

    private func begin(_ recording: SpeechRecording, recognizer: SFSpeechRecognizer?) {
        guard UIApplication.shared.applicationState != .background else {
            failStart(recording, message: "回到有词后再开始录音。")
            return
        }
        do {
            let session = AVAudioSession.sharedInstance()
            let previous = (session.category, session.mode, session.categoryOptions)
            try session.setCategory(.playAndRecord, mode: .default, options: [.defaultToSpeaker, .allowBluetooth])
            recording.restoreAudioSession = {
                try? session.setActive(false, options: .notifyOthersOnDeactivation)
                try? session.setCategory(previous.0, mode: previous.1, options: previous.2)
            }
            try session.setActive(true)

            let engine = AVAudioEngine()
            let format = engine.inputNode.outputFormat(forBus: 0)
            guard format.sampleRate > 0, format.channelCount > 0 else {
                failStart(recording, message: "无法读取当前麦克风，请检查音频设备。")
                return
            }
            guard let output = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16_000, channels: 1, interleaved: true),
                  let converter = AVAudioConverter(from: format, to: output) else {
                failStart(recording, message: "当前麦克风格式不支持，请更换音频设备。")
                return
            }
            let file = try AVAudioFile(forWriting: recording.url, settings: output.settings,
                                       commonFormat: output.commonFormat, interleaved: output.isInterleaved)
            let sink = SpeechRecordingSink(file: file, converter: converter)
            recording.sink = sink
            engine.inputNode.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
                sink.append(buffer)
            }
            recording.engine = engine
            recording.recognizer = recognizer
            let localRecognition = startRecognition(recording)
            engine.prepare()
            try engine.start()

            let limit = DispatchWorkItem { [weak self, weak recording] in
                guard let self, let recording, self.current === recording else { return }
                self.interrupt()
            }
            recording.timeLimit = limit
            DispatchQueue.main.asyncAfter(deadline: .now() + 180, execute: limit)
            recording.startCall?.resolve(["localRecognition": localRecognition])
            recording.startCall = nil
        } catch {
            failStart(recording, message: "无法开始录音，请检查麦克风后重试。")
        }
    }

    private func startRecognition(_ recording: SpeechRecording) -> Bool {
        guard let recognizer = recording.recognizer, let sink = recording.sink,
              recognizer.supportsOnDeviceRecognition, recognizer.isAvailable else { return false }
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = true
        request.taskHint = .dictation
        if #available(iOS 16, *) { request.addsPunctuation = true }

        recording.generation += 1
        let generation = recording.generation
        let task = recognizer.recognitionTask(with: request) { [weak self, weak recording] result, error in
            DispatchQueue.main.async {
                guard let self, let recording, self.current === recording,
                      recording.generation == generation else { return }
                self.speechUpdated(recording, result: result, failed: error != nil)
            }
        }
        guard sink.setSpeechRequest(request) else {
            task.cancel()
            return false
        }
        recording.task = task
        recording.recognitionDone = false
        return true
    }

    private func speechUpdated(_ recording: SpeechRecording, result: SFSpeechRecognitionResult?, failed: Bool) {
        guard !recording.recognitionDone else { return }
        if failed {
            recording.recognitionDone = true
            recording.recognitionIncomplete = true
            recording.sink?.setSpeechRequest(nil)
            resolveIfReady(recording)
            return
        }
        guard let result else { return }
        let transcription = result.bestTranscription
        let text = transcription.formattedString.trimmingCharacters(in: .whitespacesAndNewlines)
        recording.preview.update(text, timing: timing(of: result), now: ProcessInfo.processInfo.systemUptime, final: result.isFinal)
        if result.isFinal {
            recording.recognitionDone = true
            let hasWords = !recording.preview.text.isEmpty
            if text.isEmpty || recording.preview.hasUnconfirmedPrefix {
                recording.recognitionIncomplete = true
                recording.transcript.appendPreview(recording.preview.text)
            } else {
                recording.transcript.append(transcription, text: text)
            }
            recording.preview = SpeechPreview()

            // Some recognizers finish at a pause while this take is still recording.
            if recording.engine != nil, !hasWords || !startRecognition(recording) {
                recording.recognitionIncomplete = true
                recording.sink?.setSpeechRequest(nil)
            }
            resolveIfReady(recording)
        }
        guard recording.engine != nil else { return }
        let caption = joinedSpeech(recording.transcript.text, recording.preview.text)
        if !caption.isEmpty, caption != recording.lastCaption {
            recording.lastCaption = caption
            notifyListeners("partialTranscript", data: ["sessionId": recording.id, "text": caption])
        }
    }

    private func timing(of result: SFSpeechRecognitionResult) -> Range<TimeInterval>? {
        if let metadata = result.speechRecognitionMetadata {
            let start = metadata.speechStartTimestamp
            let end = start + metadata.speechDuration
            if start.isFinite, start >= 0, end.isFinite, end > start { return start..<end }
        }
        let segments = result.bestTranscription.segments
        guard let first = segments.first, let last = segments.last,
              first.timestamp.isFinite, first.timestamp >= 0, first.duration > 0,
              last.timestamp >= first.timestamp, last.duration > 0 else { return nil }
        let end = last.timestamp + last.duration
        return end.isFinite ? first.timestamp..<end : nil
    }

    private func finish(_ call: CAPPluginCall) {
        guard let recording = current, recording.id == call.getString("sessionId"), recording.startCall == nil else {
            call.reject("没有可结束的录音。")
            return
        }
        guard recording.stopCall == nil else {
            call.reject("录音正在整理。")
            return
        }
        recording.stopCall = call
        if recording.engine != nil { stopMicrophone(recording) }
        resolveIfReady(recording)
    }

    private func stopMicrophone(_ recording: SpeechRecording) {
        recording.timeLimit?.cancel()
        recording.releaseMicrophone()
        guard !recording.recognitionDone else { return }
        let deadline = DispatchWorkItem { [weak self, weak recording] in
            guard let self, let recording, self.current === recording else { return }
            recording.recognitionDone = true
            recording.recognitionIncomplete = true
            recording.task?.cancel()
            self.resolveIfReady(recording)
        }
        recording.finalDeadline = deadline
        DispatchQueue.main.asyncAfter(deadline: .now() + 2, execute: deadline)
    }

    private func interrupt() {
        guard let recording = current, recording.engine != nil else { return }
        stopMicrophone(recording)
        let cleanup = DispatchWorkItem { [weak self, weak recording] in
            guard let self, let recording, self.current === recording else { return }
            self.current = nil
            recording.dispose()
        }
        recording.cleanupDeadline = cleanup
        DispatchQueue.main.asyncAfter(deadline: .now() + 120, execute: cleanup)
        notifyListeners("recordingInterrupted", data: ["sessionId": recording.id])
        resolveIfReady(recording)
    }

    private func resolveIfReady(_ recording: SpeechRecording) {
        guard recording.engine == nil, recording.recognitionDone, let call = recording.stopCall else { return }
        current = nil
        defer { recording.dispose() }
        guard recording.hasAudio, let audio = try? Data(contentsOf: recording.url), audio.count >= 32 else {
            call.reject("未录到有效声音，请重试。")
            return
        }
        let needsServer = recording.recognitionIncomplete || recording.transcript.text.isEmpty
        var payload: [String: Any] = [
            "audioBase64": audio.base64EncodedString(),
            "mimeType": "audio/wav",
            "filename": "practice.wav",
            "transcript": joinedSpeech(recording.transcript.text, recording.preview.text),
            "needsServer": needsServer,
            "uncertain": needsServer || recording.transcript.uncertain
        ]
        if !needsServer, let confidence = recording.transcript.confidence {
            payload["confidence"] = confidence
        }
        let ranges = recording.transcript.uncertainRanges
        if !needsServer, !ranges.isEmpty {
            payload["uncertainRanges"] = ranges.map { ["start": $0.location, "length": $0.length] }
        }
        call.resolve(payload)
    }

    private func failStart(_ recording: SpeechRecording, message: String) {
        current = nil
        recording.dispose()
        recording.startCall?.reject(message)
    }
}
