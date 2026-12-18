// Trusted boot probe only. This does not accept or run model-generated input.
import Foundation
import Virtualization

final class Delegate: NSObject, VZVirtualMachineDelegate {
    func guestDidStop(_ virtualMachine: VZVirtualMachine) { exit(0) }
    func virtualMachine(_ virtualMachine: VZVirtualMachine, didStopWithError error: Error) {
        fputs("VZ_GUEST_ERROR\n", stderr); exit(1)
    }
}
let delegate = Delegate()
guard (3...4).contains(CommandLine.arguments.count) else {
    fputs("usage: boot-smoke KERNEL INITRAMFS [ISO]\n", stderr); exit(2)
}
let urls = CommandLine.arguments.dropFirst().map { URL(fileURLWithPath: $0) }
let config = VZVirtualMachineConfiguration()
config.cpuCount = 2
config.memorySize = 2 * 1024 * 1024 * 1024
let boot = VZLinuxBootLoader(kernelURL: urls[0])
boot.initialRamdiskURL = urls[1]
boot.commandLine = "console=hvc0 rdinit=/init"
config.bootLoader = boot
do {
    if urls.count == 3 {
        let disk = try VZDiskImageStorageDeviceAttachment(url: urls[2], readOnly: true)
        config.storageDevices = [VZVirtioBlockDeviceConfiguration(attachment: disk)]
    }
    let serial = VZVirtioConsoleDeviceSerialPortConfiguration()
    serial.attachment = VZFileHandleSerialPortAttachment(fileHandleForReading: nil,
                                                         fileHandleForWriting: FileHandle.standardOutput)
    config.serialPorts = [serial]
    guard config.networkDevices.isEmpty && config.directorySharingDevices.isEmpty else {
        fputs("unexpected devices\n", stderr); exit(1)
    }
    try config.validate()
    let vm = VZVirtualMachine(configuration: config)
    vm.delegate = delegate
    vm.start { result in
        if case .failure(let error) = result { fputs("start: \(error)\n", stderr); exit(1) }
        fputs("VZ_STARTED\n", stderr)
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + 120) {
        fputs("VZ_PROBE_TIMEOUT\n", stderr)
        vm.stop { _ in exit(1) }
    }
    dispatchMain()
} catch { fputs("configuration: \(error)\n", stderr); exit(1) }
