// Usage: swift pipeline/tools/linefill.swift <resume>.pdf
// Prints each bullet's gap (pt) to the true right margin (taken from the flush-right
// location/date lines). Flags SHORT (>13pt), OVERFULL (<2pt: LaTeX pushes it onto an empty line) and WRAP (2nd line).
import PDFKit
let doc = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1]))!
let page = doc.page(at: 0)!
let lines = page.selection(for: page.bounds(for: .mediaBox))!.selectionsByLine()
var counts: [Int: Int] = [:]
for l in lines { let t = (l.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
  if !t.hasPrefix("•") { let k = Int(l.bounds(for: page).maxX.rounded()); counts[k, default: 0] += 1 } }
let right = CGFloat(counts.max { $0.value < $1.value }!.key)
var bulletX: CGFloat = -1, prevWasBullet = false, bad = 0, prevBulletY: CGFloat = -1
for l in lines {
  let b = l.bounds(for: page); let t = (l.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
  if t.hasPrefix("•") && prevBulletY > 0 && prevBulletY - b.minY > 20 { print("       BLANK LINE above -> previous bullet spilled (overfull)"); bad += 1 }
  if t.hasPrefix("•") {
    if bulletX < 0 { bulletX = b.minX }
    let gap = right - b.maxX
    var flag = ""
    if gap > 13 { flag = "  <-- SHORT"; bad += 1 } else if gap < 2 { flag = "  <-- OVERFULL (spills to blank line)"; bad += 1 }
    print(String(format: "%5.1f  %@%@", gap, String(t.prefix(60)), flag)); prevWasBullet = true; prevBulletY = b.minY
  } else if prevWasBullet && b.minX > bulletX + 3 && !t.contains("World Champ") {
    print("       WRAP  -> " + String(t.prefix(60))); bad += 1; prevWasBullet = false; prevBulletY = -1
  } else { prevWasBullet = false; prevBulletY = -1 }
}
print(String(format: "right margin = %.0f pt; ", right) + (bad == 0 ? "ALL BULLETS FULL-LINE" : "\(bad) bullet(s) need fixing"))
