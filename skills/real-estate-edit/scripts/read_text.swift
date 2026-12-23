// 读图里印着的字（Mac 自带的认字功能）。check_film.py 会自己编译来用。
// read_text en|zh 图1 图2 …   印出：档名 <tab> 字
import Foundation
import ImageIO
import Vision
let a = CommandLine.arguments
for p in a.dropFirst(2) {
  autoreleasepool {
    let u = URL(fileURLWithPath: p)
    guard let s = CGImageSourceCreateWithURL(u as CFURL, nil), let im = CGImageSourceCreateImageAtIndex(s, 0, nil) else { return }
    let r = VNRecognizeTextRequest()
    r.recognitionLevel = .accurate
    r.recognitionLanguages = a[1] == "zh" ? ["zh-Hans", "en-US"] : ["en-US"]
    r.usesLanguageCorrection = false
    r.minimumTextHeight = 0.006
    try? VNImageRequestHandler(cgImage: im).perform([r])
    for o in r.results ?? [] {
      if let c = o.topCandidates(1).first { print(u.deletingPathExtension().lastPathComponent + "\t" + c.string) }
    }
  }
}
