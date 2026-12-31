import CoreGraphics
import CoreML
import Foundation
import ImageIO
import Vision

func fail(_ message: String) -> Never {
    if let data = (message + "\n").data(using: .utf8) {
        FileHandle.standardError.write(data)
    }
    exit(1)
}

guard CommandLine.arguments.count >= 2 else {
    fail("Usage: mac_ocr <image_path>")
}

let imagePath = CommandLine.arguments[1]
let imageURL = URL(fileURLWithPath: imagePath)

guard FileManager.default.fileExists(atPath: imagePath) else {
    fail("Image file not found: \(imagePath)")
}

struct TextBox {
    let text: String
    let midY: CGFloat
    let minX: CGFloat
    let height: CGFloat
}

func makeTextRequest() -> VNRecognizeTextRequest {
    let request = VNRecognizeTextRequest()
    request.revision = VNRecognizeTextRequestRevision3
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["ko-KR", "en-US"]
    request.usesLanguageCorrection = true
    if #available(macOS 13.0, *) {
        request.automaticallyDetectsLanguage = false
    }
    // Always run on CPU to avoid Metal/ANE/WindowServer stalls in headless CLI & launchd daemons.
    if #available(macOS 14.0, *) {
        if let cpuDevice = MLComputeDevice.allComputeDevices.first(where: {
            if case .cpu = $0 { return true }
            return false
        }) {
            request.setComputeDevice(cpuDevice, for: .main)
            request.setComputeDevice(cpuDevice, for: .postProcessing)
        } else {
            request.usesCPUOnly = true
        }
    } else {
        request.usesCPUOnly = true
    }
    return request
}

func extractBoxes(from request: VNRecognizeTextRequest) -> [TextBox] {
    guard let observations = request.results else { return [] }
    var boxes: [TextBox] = []
    for obs in observations {
        guard let candidate = obs.topCandidates(1).first else { continue }
        let trimmed = candidate.string.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { continue }
        let box = obs.boundingBox
        boxes.append(
            TextBox(
                text: trimmed,
                midY: box.midY,
                minX: box.minX,
                height: box.height
            )
        )
    }
    return boxes
}

let request = makeTextRequest()

do {
    // Direct URL handler natively supports PNG, JPEG, HEIC, WebP and EXIF orientation.
    let handler = VNImageRequestHandler(url: imageURL, options: [:])
    try handler.perform([request])
} catch {
    // Fallback via CGImageSource if URL handler failed on a non-standard image container.
    guard let imageSource = CGImageSourceCreateWithURL(imageURL as CFURL, nil),
          let cgImage = CGImageSourceCreateImageAtIndex(imageSource, 0, nil) else {
        fail("Vision OCR failed: \(error.localizedDescription)")
    }
    do {
        let fallbackHandler = VNImageRequestHandler(cgImage: cgImage, options: [:])
        try fallbackHandler.perform([request])
    } catch {
        fail("Vision OCR failed: \(error.localizedDescription)")
    }
}

let recognizedBoxes = extractBoxes(from: request)

// Sort top-to-bottom (Vision boundingBox origin is bottom-left, so higher midY = higher on screen).
let sortedBoxes = recognizedBoxes.sorted { a, b in
    if abs(a.midY - b.midY) > 0.0001 {
        return a.midY > b.midY
    }
    return a.minX < b.minX
}

// Group observations lying on the same visual horizontal line, then sort left-to-right.
var lines: [[TextBox]] = []
for box in sortedBoxes {
    var placed = false
    for idx in lines.indices {
        let ref = lines[idx][0]
        let avgMidY = lines[idx].map { $0.midY }.reduce(0, +) / CGFloat(lines[idx].count)
        let tolerance = max(0.012, min(box.height, ref.height) * 0.55)
        if abs(box.midY - avgMidY) <= tolerance {
            lines[idx].append(box)
            placed = true
            break
        }
    }
    if !placed {
        lines.append([box])
    }
}

lines.sort { l1, l2 in
    let y1 = l1.map { $0.midY }.reduce(0, +) / CGFloat(l1.count)
    let y2 = l2.map { $0.midY }.reduce(0, +) / CGFloat(l2.count)
    return y1 > y2
}

let outputLines: [String] = lines.map { line in
    line.sorted { $0.minX < $1.minX }
        .map { $0.text }
        .joined(separator: " ")
}

let fullText = outputLines.joined(separator: "\n")
if let data = (fullText + "\n").data(using: .utf8) {
    FileHandle.standardOutput.write(data)
}
exit(0)
