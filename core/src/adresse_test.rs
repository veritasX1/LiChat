//! 8cfc426b, tests only: names in a conversation. A device goes from „erika“ to „erika@a.example“ with the same signature key, in the middle
//! of its conversations.
use super::*;

impl Device {
    /// Like update_keys(), with another name in the leaf.
    fn test_rename(&mut self, conversation: &[u8], name: &str) -> Vec<u8> {
        let credential = CredentialWithKey { credential: BasicCredential::new(name.as_bytes().to_vec()).into(), signature_key: self.signer.to_public_vec().into() };
        let parameters = LeafNodeParameters::builder().with_credential_with_key(credential).build();
        let group = self.conversations.get_mut(conversation).unwrap();
        group.self_update(&self.provider, &self.signer, parameters).unwrap().commit().tls_serialize_detached().unwrap()
    }

    fn test_own_name(&mut self, name: &str) {
        self.identity = name.into();
        self.credential.credential = BasicCredential::new(name.as_bytes().to_vec()).into();
    }
}

fn read(device: &mut Device, packet: &[u8]) -> (String, String) {
    match device.receive(packet).unwrap() {
        Received::Message { sender, payload, .. } => (sender, String::from_utf8(payload).unwrap()),
        other => panic!("{other:?}"),
    }
}

/// erika, erika's second device, bernd, carla
fn four() -> (Vec<Device>, Vec<u8>) {
    let mut all: Vec<Device> = ["erika", "erika", "bernd", "carla"].iter().map(|n| Device::new(n).unwrap()).collect();
    let packages: Vec<_> = all[1..].iter().map(|d| d.key_packages(1).unwrap().remove(0)).collect();
    let started = all[0].start_conversation(&packages).unwrap();
    for device in &mut all[1..] {
        device.join(&started.welcome).unwrap();
    }
    (all, started.conversation)
}

fn everybody_reads_everybody(all: &mut [Device], cid: &[u8], names: &[&str]) {
    for from in 0..all.len() {
        let packet = all[from].encrypt(cid, b"Hallo").unwrap();
        for to in (0..all.len()).filter(|&to| to != from) {
            assert_eq!(read(&mut all[to], &packet), (names[from].to_string(), "Hallo".into()), "{from} an {to}");
        }
    }
}

#[test]
fn a_device_gets_its_address_in_the_middle_of_a_conversation() {
    let (mut all, cid) = four();
    let key = all[0].identity_key();
    everybody_reads_everybody(&mut all, &cid, &["erika", "erika", "bernd", "carla"]);
    let crossing_before = all[2].encrypt(&cid, b"von vorher").unwrap();              // arrives after the change
    let own_before = all[0].encrypt(&cid, b"noch als erika").unwrap();
    let commit = all[0].test_rename(&cid, "erika@a.example");
    all[0].accept(&cid).unwrap();
    all[0].test_own_name("erika@a.example");
    for device in &mut all[1..] {
        device.receive(&commit).unwrap();
    }
    assert_eq!(read(&mut all[0], &crossing_before).1, "von vorher");
    println!("Nachricht aus dem Stand davor erscheint von: {:?}", read(&mut all[2], &own_before));
    assert_eq!(all[2].members(&cid).unwrap(), ["erika@a.example", "erika", "bernd", "carla"]);
    assert_eq!(all[2].device_keys(&cid, "erika@a.example").unwrap(), [key.clone()]);
    everybody_reads_everybody(&mut all, &cid, &["erika@a.example", "erika", "bernd", "carla"]);
    // the second device, too; then a restart, a plain change of keys – the address stays
    let commit = all[1].test_rename(&cid, "erika@a.example");
    all[1].accept(&cid).unwrap();
    for i in [0, 2, 3] {
        all[i].receive(&commit).unwrap();
    }
    let saved = all[0].save(&[7; 32]).unwrap();
    all[0] = Device::load(&saved, &[7; 32]).unwrap();
    assert_eq!((all[0].identity(), all[0].identity_key()), ("erika@a.example", key.clone()));
    let commit = all[0].update_keys(&cid).unwrap();
    all[0].accept(&cid).unwrap();
    for device in &mut all[1..] {
        device.receive(&commit).unwrap();
    }
    let names = ["erika@a.example", "erika@a.example", "bernd", "carla"];
    everybody_reads_everybody(&mut all, &cid, &names);
    // new key packages carry the address and the same key
    assert_eq!(Device::key_package_owner(&all[0].key_packages(1).unwrap()[0]).unwrap(), ("erika@a.example".into(), key));
    // taking somebody out goes by the exact name
    assert!(all[2].remove_members(&cid, &["erika".into()]).is_err());
    all[2].remove_members(&cid, &["erika@a.example".into()]).unwrap();
    all[2].accept(&cid).unwrap();
    assert_eq!(all[2].members(&cid).unwrap(), ["bernd", "carla"]);
}

/// Key packages handed out before still work: the conversation begins with the old name and follows later.
#[test]
fn an_old_key_package_after_the_change() {
    let (mut erika, mut bernd) = (Device::new("erika").unwrap(), Device::new("bernd").unwrap());
    let old = erika.key_packages(1).unwrap();
    let reserve = erika.last_resort_key_package().unwrap();
    erika.test_own_name("erika@a.example");
    for package in [old, vec![reserve]] {
        let started = bernd.start_conversation(&package).unwrap();
        let cid = erika.join(&started.welcome).unwrap();
        assert_eq!(bernd.members(&cid).unwrap(), ["bernd", "erika"]);
        let commit = erika.test_rename(&cid, "erika@a.example");
        erika.accept(&cid).unwrap();
        bernd.receive(&commit).unwrap();
        assert_eq!(bernd.members(&cid).unwrap(), ["bernd", "erika@a.example"]);
        let packet = erika.encrypt(&cid, b"Hallo").unwrap();
        assert_eq!(read(&mut bernd, &packet).0, "erika@a.example");
    }
}

/// All four change at the same moment: the server's list lets one through, the others begin again on it.
#[test]
fn all_change_at_once() {
    let (mut all, cid) = four();
    let names = ["erika@a.example", "erika@a.example", "bernd@b.example", "carla@a.example"];
    let mut waiting: Vec<usize> = vec![2, 0, 3, 1];
    while !waiting.is_empty() {
        let commits: Vec<_> = waiting.iter().map(|&i| all[i].test_rename(&cid, names[i])).collect();
        let first = waiting[0];
        all[first].accept(&cid).unwrap();
        for &loser in &waiting[1..] {
            all[loser].withdraw(&cid).unwrap();
        }
        for i in (0..4).filter(|&i| i != first) {
            all[i].receive(&commits[0]).unwrap();
        }
        waiting.remove(0);
    }
    everybody_reads_everybody(&mut all, &cid, &names);
}

/// Any other name is not taken over.
#[test]
fn names_stay_what_they_are() {
    for name in ["bernd", "carla2", "carl", "bernd@a.example", "carla@", "carla@a b", "carla@A.example", "carla@a@b", ""] {
        let (mut all, cid) = four();
        let commit = all[3].test_rename(&cid, name);
        all[3].accept(&cid).unwrap();
        assert_eq!(all[0].receive(&commit), Err(Error::Rejected("carla".into())), "{name}");
        assert_eq!(all[0].members(&cid).unwrap(), ["erika", "erika", "bernd", "carla"]);
        let packet = all[3].encrypt(&cid, b"Hallo").unwrap();
        assert!(all[0].receive(&packet).is_err());
        // the rest goes on without that change
        let packet = all[2].encrypt(&cid, b"Hallo").unwrap();
        assert_eq!(read(&mut all[0], &packet).0, "bernd");
    }
    // and never from one address to another
    let (mut all, cid) = four();
    let commit = all[3].test_rename(&cid, "carla@a.example");
    all[3].accept(&cid).unwrap();
    all[0].receive(&commit).unwrap();
    for name in ["carla@b.example", "carla"] {
        let commit = all[3].test_rename(&cid, name);
        assert!(all[0].receive(&commit).is_err(), "{name}");
        all[3].withdraw(&cid).unwrap();
    }
}

/// People come in by an invitation from inside. With what a member could export, somebody makes a change that lets them in: refused.
#[allow(deprecated)]
fn from_outside(member: &Device, cid: &[u8], name: &str) -> Vec<u8> {
    let info = member.conversations[cid].export_group_info(member.provider.crypto(), &member.signer, true).unwrap().tls_serialize_detached().unwrap();
    let MlsMessageBodyIn::GroupInfo(info) = MlsMessageIn::tls_deserialize_exact(&info).unwrap().extract() else { panic!() };
    let stranger = Device::new(name).unwrap();
    let (_, commit, _) = MlsGroup::join_by_external_commit(&stranger.provider, &stranger.signer, None, info, &Device::join_config(), None, None, &[], stranger.credential.clone()).unwrap();
    commit.tls_serialize_detached().unwrap()
}

#[test]
fn nobody_comes_in_from_outside() {
    let (mut all, cid) = four();
    for name in ["bernd", "moritz"] {
        let commit = from_outside(&all[3], &cid, name);
        assert_eq!(all[0].receive(&commit), Err(Error::Rejected(String::new())), "{name}");
        assert_eq!(all[0].members(&cid).unwrap(), ["erika", "erika", "bernd", "carla"]);
    }
    everybody_reads_everybody(&mut all, &cid, &["erika", "erika", "bernd", "carla"]);
}

/// Writes linux/tests/umbenennen.json for the tests of both apps: erika's state in a group with max and moritz, and changes
/// she does not take over. cargo test --release --lib write_the_apps_data -- --ignored
#[test]
#[ignore]
fn write_the_apps_data() {
    let mut all: Vec<Device> = ["max", "erika", "moritz"].iter().map(|n| Device::new(n).unwrap()).collect();
    let packages: Vec<_> = all[1..].iter().map(|d| d.key_packages(1).unwrap().remove(0)).collect();
    let started = all[0].start_conversation(&packages).unwrap();
    for device in &mut all[1..] {
        device.join(&started.welcome).unwrap();
    }
    let cid = started.conversation;
    let hex = |b: &[u8]| b.iter().map(|b| format!("{b:02x}")).collect::<String>();
    let state = all[1].save(&[7; 32]).unwrap();
    let outside = from_outside(&all[0], &cid, "max");
    let change = all[2].test_rename(&cid, "max");
    all[2].accept(&cid).unwrap();
    let after: Vec<_> = (0..3).map(|_| format!("\"{}\"", hex(&all[2].encrypt(&cid, b"{\"t\":\"text\",\"text\":\"danach\"}").unwrap()))).collect();
    std::fs::write(concat!(env!("CARGO_MANIFEST_DIR"), "/../linux/tests/umbenennen.json"), format!(
        "{{\"gespraech\": \"{}\",\n\"erika\": \"{}\",\n\"umbenennen\": \"{}\",\n\"von_aussen\": \"{}\",\n\"danach\": [{}]}}\n",
        hex(&cid), hex(&state), hex(&change), hex(&outside), after.join(", "))).unwrap();
}

/// A device keeps its signature key, and every message says which device it is from.
#[test]
fn a_device_keeps_its_key() {
    let (mut all, cid) = four();
    let packet = all[1].encrypt(&cid, b"Hallo").unwrap();
    let Received::Message { sender, key, .. } = all[2].receive(&packet).unwrap() else { panic!() };
    assert_eq!((sender.as_str(), key), ("erika", all[1].identity_key()));
    let fresh = SignatureKeyPair::new(CIPHERSUITE.signature_algorithm()).unwrap();
    let credential = CredentialWithKey { credential: all[1].credential.credential.clone(), signature_key: fresh.to_public_vec().into() };
    let Device { conversations, provider, signer, .. } = &mut all[1];
    let bundle = conversations.get_mut(&cid).unwrap().self_update_with_new_signer(provider, signer, NewSignerBundle { signer: &fresh, credential_with_key: credential }, LeafNodeParameters::default());
    let commit = bundle.unwrap().commit().tls_serialize_detached().unwrap();
    assert_eq!(all[2].receive(&commit), Err(Error::Rejected("erika".into())));
}
