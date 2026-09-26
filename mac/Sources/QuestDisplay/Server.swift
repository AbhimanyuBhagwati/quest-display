import Foundation
import Network

/// Accepts connections from the Quest — one per open Quest window, plus the window picker.
///
/// Listens on 127.0.0.1 only, so the screen is never exposed to the network. The Quest reaches it over
/// the USB cable through `adb reverse tcp:<port> tcp:<port>`.
final class Server {
    private let options: Options
    private let listener: NWListener
    private let queue = DispatchQueue(label: "server")
    private var sessions: [ObjectIdentifier: ClientSession] = [:]

    init(options: Options) throws {
        self.options = options
        let tcp = NWProtocolTCP.Options()
        tcp.noDelay = true
        let parameters = NWParameters(tls: nil, tcp: tcp)
        parameters.allowLocalEndpointReuse = true
        parameters.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: options.port)!)
        listener = try NWListener(using: parameters)
    }

    func start() {
        listener.stateUpdateHandler = { state in
            if case .failed(let error) = state {
                log("Could not listen for the Quest: \(error)")
                exit(1)
            }
        }
        listener.newConnectionHandler = { [weak self] connection in
            guard let self else { return }
            let session = ClientSession(connection: connection, options: options) { [weak self] closed in
                self?.queue.async { self?.sessions[ObjectIdentifier(closed)] = nil }
            }
            sessions[ObjectIdentifier(session)] = session
            session.start()
        }
        listener.start(queue: queue)
    }
}
