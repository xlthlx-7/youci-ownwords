import Capacitor
import Foundation
import Security

@objc(OwnWordsCredentialsPlugin)
final class OwnWordsCredentialsPlugin: CAPPlugin, CAPBridgedPlugin {
    let identifier = "OwnWordsCredentialsPlugin"
    let jsName = "OwnWordsCredentials"
    let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "read", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "write", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "clear", returnType: CAPPluginReturnPromise)
    ]

    private func query(for call: CAPPluginCall) -> [String: Any]? {
        guard let origin = call.getString("origin"),
              let components = URLComponents(string: origin),
              components.scheme == "https", let host = components.host, !host.isEmpty,
              components.user == nil, components.password == nil,
              components.path.isEmpty, components.query == nil, components.fragment == nil else {
            call.reject("Invalid server origin.")
            return nil
        }
        return [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: (Bundle.main.bundleIdentifier ?? "com.ownwords.youci") + ".session",
            kSecAttrAccount as String: origin
        ]
    }

    @objc func read(_ call: CAPPluginCall) {
        guard var query = query(for: call) else { return }
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        query[kSecReturnData as String] = true
        var value: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &value)
        if status == errSecItemNotFound {
            call.resolve()
            return
        }
        guard status == errSecSuccess, let data = value as? Data,
              let token = String(data: data, encoding: .utf8) else {
            call.reject("Could not read the session from Keychain.")
            return
        }
        call.resolve(["token": token])
    }

    @objc func write(_ call: CAPPluginCall) {
        guard let query = query(for: call) else { return }
        guard let token = call.getString("token"), !token.isEmpty, token.utf8.count <= 1024 else {
            call.reject("Invalid session token.")
            return
        }
        let attributes: [String: Any] = [
            kSecValueData as String: Data(token.utf8),
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        ]
        let added = SecItemAdd(query.merging(attributes) { queryValue, _ in queryValue } as CFDictionary, nil)
        let status = added == errSecDuplicateItem
            ? SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
            : added
        guard status == errSecSuccess else {
            call.reject("Could not save the session to Keychain.")
            return
        }
        call.resolve()
    }

    @objc func clear(_ call: CAPPluginCall) {
        guard let query = query(for: call) else { return }
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            call.reject("Could not remove the session from Keychain.")
            return
        }
        call.resolve()
    }
}
