//! Step 1 (README): two devices, a conversation, messages both ways, a key change – and what must fail.

use lichat_core::{Device, Error, Received};

#[test]
fn messages_both_ways_and_key_change() {
    let mut erika = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();

    // Bernd's supply on the server; Erika claims one and starts the conversation.
    let supply = bernd.key_packages(3).unwrap();
    assert_eq!(supply.len(), 3);
    let started = erika.start_conversation(&supply[..1]).unwrap();
    let joined = bernd.join(&started.welcome).unwrap();
    assert_eq!(joined, started.conversation);
    assert_eq!(erika.members(&joined).unwrap(), vec!["erika", "bernd"]);
    assert_eq!(erika.safety_code(&joined).unwrap(), bernd.safety_code(&joined).unwrap());

    let hello = erika.encrypt(&joined, "Hallo Bernd!".as_bytes()).unwrap();
    assert!(!hello.windows(5).any(|w| w == b"Hallo"), "Klartext im Paket");
    assert_eq!(bernd.receive(&hello).unwrap(),
               Received::Message { conversation: joined.clone(), sender: "erika".into(), key: erika.identity_key(), payload: "Hallo Bernd!".into() });

    let reply = bernd.encrypt(&joined, b"Hallo Erika").unwrap();
    assert!(matches!(erika.receive(&reply).unwrap(), Received::Message { sender, .. } if sender == "bernd"));

    // Bernd renews his keys; Erika follows; both still talk and agree on the safety code.
    let before = erika.safety_code(&joined).unwrap();
    let commit = bernd.update_keys(&joined).unwrap();
    bernd.accept(&joined).unwrap();
    assert_eq!(erika.receive(&commit).unwrap(), Received::Changed { conversation: joined.clone(), by: "bernd".into(), key: bernd.identity_key() });
    assert_ne!(erika.safety_code(&joined).unwrap(), before);
    assert_eq!(erika.safety_code(&joined).unwrap(), bernd.safety_code(&joined).unwrap());
    let after = erika.encrypt(&joined, b"Neue Schluessel").unwrap();
    assert!(matches!(bernd.receive(&after).unwrap(), Received::Message { payload, .. } if payload == b"Neue Schluessel"));
}

#[test]
fn what_must_fail() {
    let mut erika = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let mut erna = Device::new("erna").unwrap();
    let started = erika.start_conversation(&bernd.key_packages(1).unwrap()).unwrap();
    bernd.join(&started.welcome).unwrap();
    let message = erika.encrypt(&started.conversation, b"nur fuer Bernd").unwrap();

    // Erna is not in the conversation: nothing to read.
    assert_eq!(erna.receive(&message), Err(Error::UnknownConversation));
    // A welcome for Bernd is no use to Erna.
    assert!(erna.join(&started.welcome).is_err());
    // The same message twice (replay): refused the second time.
    assert!(bernd.receive(&message).is_ok());
    assert!(bernd.receive(&message).is_err());
    // A changed byte: refused (MLS then drops that message's key – a server could as well drop the message itself).
    let mut broken = erika.encrypt(&started.conversation, b"zweite Nachricht").unwrap();
    let last = broken.len() - 1;
    broken[last] ^= 1;
    assert!(bernd.receive(&broken).is_err());
    // The conversation goes on after it.
    let third = erika.encrypt(&started.conversation, b"dritte Nachricht").unwrap();
    assert!(matches!(bernd.receive(&third), Ok(Received::Message { payload, .. }) if payload == b"dritte Nachricht"));
    // A key package with a forged signature (a server swapping in its own key): refused before anything is sent.
    let mut forged = erna.key_packages(1).unwrap().remove(0);
    let at = forged.len() - 10;
    forged[at] ^= 1;
    let result = erika.start_conversation(&[forged]);
    assert!(matches!(result, Err(Error::InvalidKeyPackage(_)) | Err(Error::Malformed(_))), "{:?}", result.as_ref().map(|s| s.conversation.len()));
}

/// Olaf 08.10. (B): groups already in step 1 – one conversation, three people, everyone reads everyone.
#[test]
fn group_of_three() {
    let mut erika = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let mut erna = Device::new("erna").unwrap();
    let packages = [bernd.key_packages(1).unwrap().remove(0), erna.key_packages(1).unwrap().remove(0)];
    let started = erika.start_conversation(&packages).unwrap();
    bernd.join(&started.welcome).unwrap();
    erna.join(&started.welcome).unwrap();
    let id = started.conversation;
    assert_eq!(erna.members(&id).unwrap(), vec!["erika", "bernd", "erna"]);
    let from_erna = erna.encrypt(&id, b"Kuchen um drei?").unwrap();
    for reader in [&mut erika, &mut bernd] {
        assert!(matches!(reader.receive(&from_erna).unwrap(), Received::Message { sender, .. } if sender == "erna"));
    }
    // Bernd renews his keys: both others follow, the group still talks.
    let commit = bernd.update_keys(&id).unwrap();
    bernd.accept(&id).unwrap();
    erika.receive(&commit).unwrap();
    erna.receive(&commit).unwrap();
    assert_eq!(erika.safety_code(&id).unwrap(), erna.safety_code(&id).unwrap());
    let from_anna = erika.encrypt(&id, b"Ja!").unwrap();
    assert!(matches!(erna.receive(&from_anna).unwrap(), Received::Message { payload, .. } if payload == b"Ja!"));
}

/// The state survives a restart only sealed: saved, loaded with the key, the conversation goes on; wrong key refused.
#[test]
fn save_and_load() {
    let key = [7u8; 32];
    let mut erika = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let spare = bernd.key_packages(2).unwrap();
    let started = erika.start_conversation(&spare[..1]).unwrap();
    bernd.join(&started.welcome).unwrap();
    let id = started.conversation;

    let sealed = bernd.save(&key).unwrap();
    assert!(!sealed.windows(5).any(|w| w == b"bernd"), "Identität im Klartext");
    assert!(Device::load(&sealed, &[8u8; 32]).is_err());
    let mut bernd = Device::load(&sealed, &key).unwrap();
    assert_eq!(bernd.identity(), "bernd");
    assert_eq!(bernd.conversations(), vec![id.clone()]);

    let hello = erika.encrypt(&id, b"nach dem Neustart").unwrap();
    assert!(matches!(bernd.receive(&hello).unwrap(), Received::Message { payload, .. } if payload == b"nach dem Neustart"));
    let back = bernd.encrypt(&id, b"bin wieder da").unwrap();
    assert!(matches!(erika.receive(&back).unwrap(), Received::Message { sender, .. } if sender == "bernd"));

    // The unused key package from before the restart still works (its private key came along).
    let mut erna = Device::new("erna").unwrap();
    let late = erna.start_conversation(&spare[1..]).unwrap();
    assert!(bernd.join(&late.welcome).is_ok());
}

#[test]
fn last_resort_and_owner() {
    let mut erika = Device::new("erika").unwrap();
    let mut erna = Device::new("erna").unwrap();
    let bernd = Device::new("bernd").unwrap();

    // Who a key package belongs to – the app checks it against the directory.
    let reserve = bernd.last_resort_key_package().unwrap();
    assert_eq!(Device::key_package_owner(&reserve).unwrap(), ("bernd".to_string(), bernd.identity_key()));
    let mut forged = reserve.clone();
    let last = forged.len() - 1;
    forged[last] ^= 1;
    assert!(Device::key_package_owner(&forged).is_err());

    // The reserve can start more than one conversation (an ordinary key package only one).
    let mut bernd = bernd;
    let first = erika.start_conversation(&[reserve.clone()]).unwrap();
    assert_eq!(bernd.join(&first.welcome).unwrap(), first.conversation);
    let second = erna.start_conversation(&[reserve]).unwrap();
    assert_eq!(bernd.join(&second.welcome).unwrap(), second.conversation);

    let once = bernd.key_packages(1).unwrap();
    let a = erika.start_conversation(&once).unwrap();
    bernd.join(&a.welcome).unwrap();
    let b = erna.start_conversation(&once).unwrap();
    assert!(bernd.join(&b.welcome).is_err(), "gewöhnliches Key-Package zweimal benutzt");
}

#[test]
fn remove_a_member() {
    let mut erika = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let mut erna = Device::new("erna").unwrap();
    let mut supply = bernd.key_packages(1).unwrap();
    supply.extend(erna.key_packages(1).unwrap());
    let started = erika.start_conversation(&supply).unwrap();
    let cid = started.conversation.clone();
    bernd.join(&started.welcome).unwrap();
    erna.join(&started.welcome).unwrap();

    let commit = erika.remove_members(&cid, &["erna".to_string()]).unwrap();
    erika.accept(&cid).unwrap();
    assert_eq!(erika.members(&cid).unwrap(), vec!["erika", "bernd"]);
    assert_eq!(bernd.receive(&commit).unwrap(), Received::Changed { conversation: cid.clone(), by: "erika".into(), key: erika.identity_key() });
    assert_eq!(bernd.members(&cid).unwrap(), vec!["erika", "bernd"]);
    assert_eq!(erna.receive(&commit).unwrap(), Received::Removed { conversation: cid.clone(), by: "erika".into() });
    assert!(erna.conversations().is_empty());

    // What follows is for Erika and Bernd only – Erna cannot read it any more.
    let after = erika.encrypt(&cid, b"ohne Erna").unwrap();
    assert!(matches!(bernd.receive(&after).unwrap(), Received::Message { payload, .. } if payload == b"ohne Erna"));
    assert!(erna.receive(&after).is_err());
    assert!(erika.remove_members(&cid, &["niemand".to_string()]).is_err());
}

#[test]
fn add_a_member_later() {
    let mut erika = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let mut erna = Device::new("erna").unwrap();
    let started = erika.start_conversation(&bernd.key_packages(1).unwrap()).unwrap();
    let cid = started.conversation.clone();
    bernd.join(&started.welcome).unwrap();
    let before = erika.encrypt(&cid, b"vor Erna").unwrap();
    let added = erika.add_members(&cid, &erna.key_packages(1).unwrap()).unwrap();
    erika.accept(&cid).unwrap();
    assert_eq!(bernd.receive(&added.conversation).unwrap(), Received::Changed { conversation: cid.clone(), by: "erika".into(), key: erika.identity_key() });
    assert_eq!(erna.join(&added.welcome).unwrap(), cid);
    assert_eq!(bernd.members(&cid).unwrap(), vec!["erika", "bernd", "erna"]);
    // Erna reads what comes after – not what was before (MLS: no history for newcomers).
    let after = bernd.encrypt(&cid, b"mit Erna").unwrap();
    assert!(matches!(erna.receive(&after).unwrap(), Received::Message { payload, .. } if payload == b"mit Erna"));
    assert!(erna.receive(&before).is_err());
    assert_eq!(erika.safety_code(&cid).unwrap(), erna.safety_code(&cid).unwrap());
}

#[test]
fn a_message_crossing_a_change_stays_readable() {
    let mut erika = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let erna = Device::new("erna").unwrap();
    let started = erika.start_conversation(&bernd.key_packages(1).unwrap()).unwrap();
    let cid = started.conversation.clone();
    bernd.join(&started.welcome).unwrap();
    let crossing = bernd.encrypt(&cid, b"zwei").unwrap();          // sent before Bernd knows of the change
    let added = erika.add_members(&cid, &erna.key_packages(1).unwrap()).unwrap();
    erika.accept(&cid).unwrap();
    assert!(matches!(erika.receive(&crossing).unwrap(), Received::Message { payload, .. } if payload == b"zwei"));
    bernd.receive(&added.conversation).unwrap();
}

/// Card da5cbfcb: a person with two devices (both „erika“) – the second joins later, reads what follows, and can be
/// taken out alone by its key while the first stays.
#[test]
fn two_devices_of_one_person() {
    let mut phone = Device::new("erika").unwrap();
    let mut laptop = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let started = phone.start_conversation(&bernd.key_packages(1).unwrap()).unwrap();
    let cid = started.conversation.clone();
    bernd.join(&started.welcome).unwrap();
    let added = phone.add_members(&cid, &laptop.key_packages(1).unwrap()).unwrap();
    phone.accept(&cid).unwrap();
    bernd.receive(&added.conversation).unwrap();
    laptop.join(&added.welcome).unwrap();
    assert_eq!(phone.device_keys(&cid, "erika").unwrap().len(), 2);
    let hello = bernd.encrypt(&cid, b"an beide").unwrap();
    for device in [&mut phone, &mut laptop] {
        assert!(matches!(device.receive(&hello).unwrap(), Received::Message { payload, .. } if payload == b"an beide"));
    }
    let mine = laptop.encrypt(&cid, b"vom Laptop").unwrap();
    assert!(matches!(phone.receive(&mine).unwrap(), Received::Message { sender, .. } if sender == "erika"));
    bernd.receive(&mine).unwrap();
    let commit = phone.remove_device(&cid, &laptop.identity_key()).unwrap();
    phone.accept(&cid).unwrap();
    assert_eq!(phone.device_keys(&cid, "erika").unwrap(), vec![phone.identity_key()]);
    bernd.receive(&commit).unwrap();
    assert_eq!(laptop.receive(&commit).unwrap(), Received::Removed { conversation: cid.clone(), by: "erika".into() });
    let after = bernd.encrypt(&cid, b"nur Handy").unwrap();
    assert!(phone.receive(&after).is_ok());
    assert!(phone.remove_device(&cid, &laptop.identity_key()).is_err());
}

/// Michelle 09.10.: right after the phone signed out another device, Bernd (not yet fetched) writes in the old epoch – the
/// phone must still read it.
#[test]
fn a_message_from_before_a_device_removal_stays_readable() {
    let mut phone = Device::new("erika").unwrap();
    let mut laptop = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let started = phone.start_conversation(&bernd.key_packages(1).unwrap()).unwrap();
    let cid = started.conversation.clone();
    bernd.join(&started.welcome).unwrap();
    let added = phone.add_members(&cid, &laptop.key_packages(1).unwrap()).unwrap();
    phone.accept(&cid).unwrap();
    bernd.receive(&added.conversation).unwrap();
    laptop.join(&added.welcome).unwrap();
    let commit = phone.remove_device(&cid, &laptop.identity_key()).unwrap();
    phone.accept(&cid).unwrap();
    let late = bernd.encrypt(&cid, b"nach dem Abmelden").unwrap(); // Bernd has not seen the commit yet
    assert!(matches!(phone.receive(&late).unwrap(), Received::Message { payload, .. } if payload == b"nach dem Abmelden"));
    bernd.receive(&commit).unwrap();
}

/// Michelle 09.10.: a packet that cannot be decrypted still names its conversation (shown there, not swallowed).
#[test]
fn an_unreadable_packet_still_names_its_conversation() {
    let mut erika = Device::new("erika").unwrap();
    let mut bernd = Device::new("bernd").unwrap();
    let started = erika.start_conversation(&bernd.key_packages(1).unwrap()).unwrap();
    bernd.join(&started.welcome).unwrap();
    let packet = erika.encrypt(&started.conversation, b"hallo").unwrap();
    assert_eq!(Device::conversation_of(&packet).unwrap(), started.conversation);
    assert!(Device::conversation_of(b"Unsinn").is_err());
}

/// Michelle 02.11.: two devices committed in the same epoch; the one whose commit lost stayed on its own branch and read
/// nothing after it. Another member takes it out and in again – the welcome must replace the stale group, but only forward
/// and only from someone who was already in it.
#[test]
fn a_split_off_device_is_taken_in_again() {
    let mut erika = Device::new("erika").unwrap();
    let mut mia = Device::new("mia").unwrap();
    let mut mia2 = Device::new("mia").unwrap();
    let xaver = Device::new("xaver").unwrap();
    let mut packages = mia.key_packages(1).unwrap();
    packages.extend(mia2.key_packages(1).unwrap());
    let started = erika.start_conversation(&packages).unwrap();
    let cid = started.conversation.clone();
    mia.join(&started.welcome).unwrap();
    mia2.join(&started.welcome).unwrap();
    let old_welcome = started.welcome.clone();
    // both of Mia's devices add Xaver at once; Erika and mia2 follow mia2's commit, mia keeps its own
    let _lost = mia.add_members(&cid, &xaver.key_packages(1).unwrap()).unwrap();
    mia.accept(&cid).unwrap();
    let won = mia2.add_members(&cid, &xaver.key_packages(1).unwrap()).unwrap();
    mia2.accept(&cid).unwrap();
    erika.receive(&won.conversation).unwrap();
    assert!(mia.receive(&won.conversation).is_err());
    assert!(mia.receive(&erika.encrypt(&cid, b"weg").unwrap()).is_err());
    // a replayed old welcome may not turn the clock back
    assert!(mia.join(&old_welcome).is_err());
    // Erika takes only the split-off device in again: its leaf out, a fresh key package of it in – one commit
    let key = vec![mia.identity_key()];
    assert!(erika.take_in_again(&cid, &key, &xaver.key_packages(1).unwrap()).is_err());   // another device's key: refused
    let zora = Device::new("zora").unwrap();
    assert!(erika.take_in_again(&cid, &[zora.identity_key()], &zora.key_packages(1).unwrap()).is_err());   // not in it
    let again = erika.take_in_again(&cid, &key, &mia.key_packages(1).unwrap()).unwrap();
    erika.accept(&cid).unwrap();
    mia2.receive(&again.conversation).unwrap();           // mia2 was fine: an ordinary commit, it stays as it is
    assert_eq!(mia.join(&again.welcome).unwrap(), cid);
    assert_eq!(erika.device_keys(&cid, "mia").unwrap().len(), 2);
    let hello = erika.encrypt(&cid, b"wieder da").unwrap();
    assert!(matches!(mia.receive(&hello).unwrap(), Received::Message { payload, .. } if payload == b"wieder da"));
    let back = mia.encrypt(&cid, b"ich lese wieder").unwrap();
    for device in [&mut erika, &mut mia2] {
        assert!(matches!(device.receive(&back).unwrap(), Received::Message { payload, .. } if payload == b"ich lese wieder"));
    }
}

/// A welcome into another conversation leaves the ones this device holds untouched.
#[test]
fn a_welcome_elsewhere_leaves_a_conversation_alone() {
    let mut erika = Device::new("erika").unwrap();
    let mut mia = Device::new("mia").unwrap();
    let started = erika.start_conversation(&mia.key_packages(1).unwrap()).unwrap();
    let cid = started.conversation.clone();
    mia.join(&started.welcome).unwrap();
    let mut eve = Device::new("eve").unwrap();
    let other = eve.start_conversation(&mia.key_packages(1).unwrap()).unwrap();
    assert_ne!(mia.join(&other.welcome).unwrap(), cid);
    assert!(mia.receive(&erika.encrypt(&cid, b"noch da").unwrap()).is_ok());
}

/// 5f2fec5e: two change the group at the same moment. Only the first change counts; the other device drops its own, takes
/// the first over and changes the group again on top of it – nobody splits off.
#[test]
fn two_changes_at_once_end_in_one_group() {
    let mut max = Device::new("max").unwrap();
    let mut erika = Device::new("erika").unwrap();
    let (paul, carla) = (Device::new("paul").unwrap(), Device::new("carla").unwrap());
    let started = max.start_conversation(&erika.key_packages(1).unwrap()).unwrap();
    let cid = started.conversation.clone();
    erika.join(&started.welcome).unwrap();
    let (at_max, at_erika) = (max.turn(&cid).unwrap(), erika.turn(&cid).unwrap());
    assert_eq!((&at_max.list, at_max.epoch, &at_max.access), (&at_erika.list, at_erika.epoch, &at_erika.access));
    assert!(at_max.next.is_none() && !at_max.list.windows(cid.len()).any(|w| w == cid));

    let (pauls, carlas) = (paul.key_packages(1).unwrap(), carla.key_packages(1).unwrap());
    let first = max.add_members(&cid, &pauls).unwrap();
    erika.add_members(&cid, &carlas).unwrap();
    assert_eq!(Device::about(&first.conversation).unwrap(), (cid.clone(), at_max.epoch, true));
    // a prepared change survives a restart, and so does dropping it
    let key = [7u8; 32];
    let mut max = Device::load(&max.save(&key).unwrap(), &key).unwrap();
    let promised = max.turn(&cid).unwrap().next.unwrap();
    max.accept(&cid).unwrap();
    erika.withdraw(&cid).unwrap();
    let mut erika = Device::load(&erika.save(&key).unwrap(), &key).unwrap();
    erika.receive(&first.conversation).unwrap();
    let second = erika.add_members(&cid, &carlas).unwrap();       // the same key package: it was never used
    let now = erika.turn(&cid).unwrap();
    assert_eq!(now.epoch, at_max.epoch + 1);
    use openmls_traits::{crypto::OpenMlsCrypto, types::HashType, OpenMlsProvider};
    let provider = openmls_rust_crypto::OpenMlsRustCrypto::default();
    assert_eq!(promised, provider.crypto().hash(HashType::Sha2_256, &now.access).unwrap());
    erika.accept(&cid).unwrap();
    max.receive(&second.conversation).unwrap();

    let (mut paul, mut carla) = (paul, carla);
    paul.join(&first.welcome).unwrap();
    paul.receive(&second.conversation).unwrap();
    carla.join(&second.welcome).unwrap();
    let hello = carla.encrypt(&cid, b"alle da").unwrap();
    assert!(!Device::about(&hello).unwrap().2);
    for device in [&mut max, &mut erika, &mut paul] {
        assert!(matches!(device.receive(&hello).unwrap(), Received::Message { payload, .. } if payload == b"alle da"));
    }
    // whoever was removed cannot tell the next access
    let out = max.remove_members(&cid, &["carla".to_string()]).unwrap();
    max.accept(&cid).unwrap();
    let before = carla.turn(&cid).unwrap().access;
    carla.receive(&out).unwrap();
    assert_ne!(before, max.turn(&cid).unwrap().access);
    assert!(carla.turn(&cid).is_err());
}
