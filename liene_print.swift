import Foundation
import IOBluetooth

// ── Configuration ──

var btAddr = "F0-13-C1-68-03-73"
let FRAME_MARKER: UInt8 = 0x7E

// ── Argument parsing ──

var imagePath: String? = nil
var pltPath: String? = nil
var copies = 1
var statusMode = false

var i = 1
while i < CommandLine.arguments.count {
    let arg = CommandLine.arguments[i]
    switch arg {
    case "--cut":
        i += 1; if i < CommandLine.arguments.count { pltPath = CommandLine.arguments[i] }
    case "--addr":
        i += 1; if i < CommandLine.arguments.count { btAddr = CommandLine.arguments[i] }
    case "--copies":
        i += 1; if i < CommandLine.arguments.count { copies = Int(CommandLine.arguments[i]) ?? 1 }
    case "--status":
        statusMode = true
    default:
        if imagePath == nil { imagePath = arg }
    }
    i += 1
}

// ── Status mode: connect, query, print JSON, exit ──

if statusMode {
    guard let dev = IOBluetoothDevice(addressString: btAddr) else {
        print("{\"error\": \"device_not_found\", \"addr\": \"\(btAddr)\"}"); exit(1)
    }
    if !dev.isConnected() { dev.openConnection(); runLoop(5, until: { dev.isConnected() }) }
    guard dev.isConnected() else {
        print("{\"error\": \"connection_failed\", \"addr\": \"\(btAddr)\"}"); exit(1)
    }

    let h22s = RFCOMMHandler(); var ch22sRef: IOBluetoothRFCOMMChannel? = nil
    guard dev.openRFCOMMChannelSync(&ch22sRef, withChannelID: 22, delegate: h22s) == kIOReturnSuccess,
          let ch22s = ch22sRef else {
        print("{\"error\": \"control_channel_failed\"}"); exit(1)
    }
    runLoop(5, until: { h22s.openDone }); runLoop(3, until: { h22s.newData })
    h22s.received.removeAll(); h22s.newData = false
    send(ch22s, Data([0xFF, 0x55, 0x02, 0x00, 0xEE, 0x10]))
    runLoop(2, until: { h22s.newData })

    let hds = RFCOMMHandler(); var ch2sRef: IOBluetoothRFCOMMChannel? = nil
    guard dev.openRFCOMMChannelSync(&ch2sRef, withChannelID: 2, delegate: hds) == kIOReturnSuccess,
          let ch2s = ch2sRef else {
        print("{\"error\": \"data_channel_failed\"}"); exit(1)
    }
    runLoop(5, until: { hds.openDone })
    guard hds.isOpen else { print("{\"error\": \"data_channel_not_open\"}"); exit(1) }

    if let s = sendAndReceive(ch2s, hds, buildJsonPkt(method: "device_status", params: [String: Any](), id: 1)) {
        print(s)
    } else {
        print("{\"error\": \"no_response\"}")
    }

    ch2s.close(); ch22s.close(); runLoop(1)
    exit(0)
}

guard let imagePath = imagePath else {
    print("Usage: liene_print <image> [--cut <file.plt>] [--addr XX-XX-XX-XX-XX-XX] [--copies N]")
    print("")
    print("Modes:")
    print("  liene_print photo.jpg                          Print only")
    print("  liene_print photo.jpg --cut cutpath.plt        Print + cut (combo)")
    print("  liene_print --status                           Query printer status (JSON)")
    print("")
    print("Options:")
    print("  --addr    Printer Bluetooth address (default: F0-13-C1-68-03-73)")
    print("  --copies  Number of copies (default: 1)")
    exit(0)
}

let comboMode = pltPath != nil

// ── Hannto protocol helpers ──

func runLoop(_ s: Double, until c: @escaping () -> Bool = { false }) {
    let d = Date(timeIntervalSinceNow: s)
    while Date() < d { RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.01)); if c() { return } }
}

func buildHanntoPacket(connectType: UInt8, interactive: UInt8, encoding: UInt8,
                       msgSn: UInt32, pkgTotal: UInt16 = 1, pkgNum: UInt16 = 1,
                       subpackage: Bool = false, body: [UInt8]) -> Data {
    let bodyLen = body.count
    var pkt = [UInt8](repeating: 0, count: bodyLen + 22)
    pkt[0] = FRAME_MARKER; pkt[1] = 100; pkt[2] = 0
    pkt[3] = connectType; pkt[4] = interactive; pkt[5] = encoding
    for j in 6...9 { pkt[j] = 0 }
    pkt[10] = UInt8(msgSn & 0xFF); pkt[11] = UInt8((msgSn >> 8) & 0xFF)
    pkt[12] = UInt8((msgSn >> 16) & 0xFF); pkt[13] = UInt8((msgSn >> 24) & 0xFF)
    pkt[14] = UInt8(pkgTotal & 0xFF); pkt[15] = UInt8((pkgTotal >> 8) & 0xFF)
    pkt[16] = UInt8(pkgNum & 0xFF); pkt[17] = UInt8((pkgNum >> 8) & 0xFF)
    var attr: UInt16 = UInt16(bodyLen & 0x3FF)
    if subpackage { attr |= 0x2000 }
    pkt[18] = UInt8(attr & 0xFF); pkt[19] = UInt8((attr >> 8) & 0xFF)
    for j in 0..<bodyLen { pkt[20 + j] = body[j] }
    var cs: UInt8 = 0
    for j in 1..<(bodyLen + 20) { cs = cs &+ pkt[j] }
    pkt[bodyLen + 20] = cs; pkt[bodyLen + 21] = FRAME_MARKER
    return Data(pkt)
}

func buildJsonPkt(method: String, params: Any, id: Int) -> Data {
    let dict: [String: Any] = ["id": id, "method": method, "params": params]
    let jsonData = try! JSONSerialization.data(withJSONObject: dict)
    return buildHanntoPacket(connectType: 1, interactive: 6, encoding: 3, msgSn: UInt32(id), body: Array(jsonData))
}

class RFCOMMHandler: NSObject, IOBluetoothRFCOMMChannelDelegate {
    var received = Data(); var isOpen = false; var openDone = false; var newData = false
    func rfcommChannelOpenComplete(_ c: IOBluetoothRFCOMMChannel!, status e: IOReturn) {
        isOpen = (e == kIOReturnSuccess); openDone = true
    }
    func rfcommChannelClosed(_ c: IOBluetoothRFCOMMChannel!) {
        print("  [channel closed]"); isOpen = false
    }
    func rfcommChannelData(_ c: IOBluetoothRFCOMMChannel!, data p: UnsafeMutableRawPointer!, length l: Int) {
        received.append(Data(bytes: p, count: l)); newData = true
    }
}

func send(_ c: IOBluetoothRFCOMMChannel, _ d: Data) {
    var m = d
    m.withUnsafeMutableBytes { p in
        let _ = c.writeSync(p.baseAddress!, length: UInt16(d.count))
    }
}

func parseResponse(_ data: Data) -> String? {
    guard let start = data.firstIndex(of: FRAME_MARKER) else { return nil }
    let d = data.suffix(from: start); guard d.count >= 23 else { return nil }
    let base = d.startIndex
    let attr = UInt16(d[base + 18]) | (UInt16(d[base + 19]) << 8)
    let bodyLen = Int(attr & 0x3FF)
    guard d.count >= 20 + bodyLen else { return nil }
    return String(data: d[(base + 20)..<(base + 20 + bodyLen)], encoding: .utf8)
}

func sendAndReceive(_ ch: IOBluetoothRFCOMMChannel, _ h: RFCOMMHandler, _ pkt: Data, timeout: Double = 10.0) -> String? {
    h.received.removeAll(); h.newData = false
    send(ch, pkt); runLoop(timeout, until: { h.newData })
    if h.newData { runLoop(0.5) }
    return h.received.isEmpty ? nil : parseResponse(h.received)
}

func extractJobId(_ response: String) -> Int {
    guard let jd = response.data(using: .utf8),
          let jo = try? JSONSerialization.jsonObject(with: jd) as? [String: Any],
          let res = jo["result"] as? [String: Any] else { return 0 }
    return (res["job_id"] as? Int) ?? (res["job-id"] as? Int) ?? 0
}

func sendChunked(_ ch: IOBluetoothRFCOMMChannel, data: Data, jobId: Int) {
    let chunkSize = 892
    let totalChunks = (data.count + chunkSize - 1) / chunkSize
    let jb: [UInt8] = [UInt8(jobId & 0xFF), UInt8((jobId >> 8) & 0xFF),
                       UInt8((jobId >> 16) & 0xFF), UInt8((jobId >> 24) & 0xFF)]
    for k in 0..<totalChunks {
        let s = k * chunkSize; let e = min(s + chunkSize, data.count)
        var body = jb; body.append(contentsOf: Array(data[s..<e]))
        send(ch, buildHanntoPacket(connectType: 2, interactive: 6, encoding: 2,
                                   msgSn: UInt32(k + 1), pkgTotal: UInt16(totalChunks),
                                   pkgNum: UInt16(k + 1), subpackage: true, body: body))
        if k % 50 == 0 || k == totalChunks - 1 { print("  Chunk \(k + 1)/\(totalChunks)") }
        runLoop(0.02)
    }
}

// ── Connect ──

print("=== Liene PixCut S1 ===")
print("Mode: \(comboMode ? "Print + Cut" : "Print only")\n")

guard let dev = IOBluetoothDevice(addressString: btAddr) else {
    print("ERROR: Device not found at \(btAddr)"); exit(1)
}
if !dev.isConnected() { print("Connecting..."); dev.openConnection(); runLoop(5, until: { dev.isConnected() }) }
guard dev.isConnected() else { print("ERROR: Cannot connect to \(btAddr)"); exit(1) }

// Open control channel (ch22) and send iAP2 trigger
let h22 = RFCOMMHandler(); var ch22Ref: IOBluetoothRFCOMMChannel? = nil
guard dev.openRFCOMMChannelSync(&ch22Ref, withChannelID: 22, delegate: h22) == kIOReturnSuccess,
      let ch22 = ch22Ref else { print("ERROR: Cannot open control channel"); exit(1) }
runLoop(5, until: { h22.openDone }); runLoop(3, until: { h22.newData })
h22.received.removeAll(); h22.newData = false
send(ch22, Data([0xFF, 0x55, 0x02, 0x00, 0xEE, 0x10]))
runLoop(2, until: { h22.newData })

// Open data channel (ch2)
let hd = RFCOMMHandler(); var ch2Ref: IOBluetoothRFCOMMChannel? = nil
guard dev.openRFCOMMChannelSync(&ch2Ref, withChannelID: 2, delegate: hd) == kIOReturnSuccess,
      let ch2 = ch2Ref else { print("ERROR: Cannot open data channel"); exit(1) }
runLoop(5, until: { hd.openDone })
guard hd.isOpen else { print("ERROR: Data channel not open"); exit(1) }
print("Connected!\n")

var msgId = 0

// Query status
msgId += 1
if let s = sendAndReceive(ch2, hd, buildJsonPkt(method: "device_status", params: [String: Any](), id: msgId)) {
    print("Status: \(s)\n")
}

// Load files
let imageData = try! Data(contentsOf: URL(fileURLWithPath: imagePath))
let ext = (imagePath as NSString).pathExtension.lowercased()
print("Image: \(imagePath) (\(imageData.count) bytes)")

var jobId = 0

if comboMode {
    // ═══════════════════════════════════════════════════════
    // COMBO MODE: Print + Cut
    // Uses combo-job (hyphenated) with spec-type:1
    // Data order: PLT first, then image
    // No confirm_job needed
    // ═══════════════════════════════════════════════════════
    let pltData = try! Data(contentsOf: URL(fileURLWithPath: pltPath!))
    print("PLT:   \(pltPath!) (\(pltData.count) bytes)\n")

    msgId += 1
    let docFormat = ext == "png" ? 10 : 9
    let comboJson: [String: Any] = [
        "id": msgId,
        "method": "combo-job",
        "spec-type": 1,
        "params": [
            [
                "id": 0,
                "method": "print-job",
                "spec-type": 0,
                "params": [
                    "channel": 528,
                    "copies": copies,
                    "document-format": docFormat,
                    "document-name": (imagePath as NSString).lastPathComponent,
                    "file-size": imageData.count,
                    "job-type": 600,
                    "media-size": 5013,
                    "media-type": 2030,
                ] as [String: Any]
            ] as [String: Any],
            [
                "id": 0,
                "method": "cut-job",
                "spec-type": 0,
                "params": [
                    "channel": 528,
                    "copies": copies,
                    "document-format": 18,
                    "document-name": "\(Int(Date().timeIntervalSince1970 * 1000)).plt",
                    "file-size": pltData.count,
                    "job-type": 600,
                    "media-size": 5013,
                    "media-type": 2030,
                ] as [String: Any]
            ] as [String: Any],
        ] as [[String: Any]]
    ]

    let jsonData = try! JSONSerialization.data(withJSONObject: comboJson)
    let comboPkt = buildHanntoPacket(connectType: 1, interactive: 6, encoding: 3, msgSn: UInt32(msgId), body: Array(jsonData))

    print("Creating combo job...")
    if let r = sendAndReceive(ch2, hd, comboPkt) {
        print("  Response: \(r)")
        jobId = extractJobId(r)
    } else {
        print("  No response!")
    }
    print("  Job ID: \(jobId)\n")
    guard jobId > 0 else { print("ERROR: Failed to create combo job"); ch2.close(); ch22.close(); runLoop(1); exit(1) }

    // Send PLT first, then image
    var combinedData = Data()
    combinedData.append(pltData)
    combinedData.append(imageData)

    print("Sending \(combinedData.count) bytes (PLT + image)...")
    sendChunked(ch2, data: combinedData, jobId: jobId)
    print("  Sent!\n")

} else {
    // ═══════════════════════════════════════════════════════
    // PRINT ONLY MODE
    // Uses print_job (underscore) with job_type:0
    // Requires confirm_job after data transfer
    // ═══════════════════════════════════════════════════════
    print("")

    msgId += 1
    let params: [String: Any] = [
        "file_size": imageData.count,
        "file_name": (imagePath as NSString).lastPathComponent,
        "copies": copies,
        "file_type": ext == "png" ? 12 : 11,
        "job_type": 0,
        "channel": 528,
        "media_type": 2030,
        "media_size": 5013,
        "picture_size": imageData.count,
        "send_time": Int(Date().timeIntervalSince1970),
        "os": "m_",
    ]

    print("Creating print job...")
    if let r = sendAndReceive(ch2, hd, buildJsonPkt(method: "print_job", params: params, id: msgId)) {
        print("  Response: \(r)")
        jobId = extractJobId(r)
    }
    print("  Job ID: \(jobId)\n")
    guard jobId > 0 else { print("ERROR: Failed to create print job"); ch2.close(); ch22.close(); runLoop(1); exit(1) }

    print("Sending \(imageData.count) bytes...")
    sendChunked(ch2, data: imageData, jobId: jobId)
    print("  Sent!\n")
    runLoop(1.0)

    // Confirm (required for print-only)
    msgId += 1
    print("Confirming job...")
    if let r = sendAndReceive(ch2, hd, buildJsonPkt(method: "confirm_job", params: [jobId], id: msgId), timeout: 15.0) {
        print("  Response: \(r)\n")
    }
}

// ── Monitor progress ──

print("Monitoring...")
for tick in 0..<100 {
    runLoop(3.0); msgId += 1
    if let s = sendAndReceive(ch2, hd, buildJsonPkt(method: "device_status", params: [String: Any](), id: msgId)) {
        print("  [\(tick * 3)s] \(s)")
        if s.contains("\"category\":\"idle\"") && s.contains("\"sub_category\":\"idle\"") {
            print("\n  Complete!")
            break
        }
        if let jd = s.data(using: .utf8), let jo = try? JSONSerialization.jsonObject(with: jd) as? [String: Any],
           let res = jo["result"] as? [String: Any], let e = res["error"] as? Int, e != 0 {
            print("\n  ERROR: \(e)")
            break
        }
    }
    if !hd.isOpen { print("  Connection lost!"); break }
}

ch2.close(); ch22.close(); runLoop(1)
print("\nDone.")
