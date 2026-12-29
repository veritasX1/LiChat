//! The core for Python (Ubuntu app, lichat-cli): `import lichat_core`. Bytes in, bytes out; errors as ValueError.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::{Device as Core, Error, Received};

// Whose: a change the roles in that group do not allow (rollen.rs).
pyo3::create_exception!(lichat_core, NotAllowed, pyo3::exceptions::PyPermissionError);

/// PermissionError(whose, or ""): a change that is not taken over (lib.rs, Rejected).
fn err(e: Error) -> PyErr {
    match e {
        Error::Rejected(by) => pyo3::exceptions::PyPermissionError::new_err(by),
        Error::NotAllowed(by) => NotAllowed::new_err(by),
        Error::Contradiction => pyo3::exceptions::PyLookupError::new_err("widerspruch"),
        Error::Unvouched => pyo3::exceptions::PyLookupError::new_err("unverbuergt"),
        e => PyValueError::new_err(e.to_string()),
    }
}

fn key(bytes: &[u8]) -> PyResult<[u8; 32]> {
    bytes.try_into().map_err(|_| PyValueError::new_err("Schlüssel muss 32 Bytes haben"))
}

// Send: the app calls it from its worker and its window thread – never at the same time, every call holds the GIL.
#[pyclass]
struct Device {
    inner: Core,
}

#[pymethods]
impl Device {
    #[new]
    fn new(identity: &str) -> PyResult<Self> {
        Ok(Self { inner: Core::new(identity).map_err(err)? })
    }

    #[staticmethod]
    fn load(sealed: &[u8], key_bytes: &[u8]) -> PyResult<Self> {
        Ok(Self { inner: Core::load(sealed, &key(key_bytes)?).map_err(err)? })
    }

    fn save<'py>(&self, py: Python<'py>, key_bytes: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.save(&key(key_bytes)?).map_err(err)?))
    }

    #[getter]
    fn identity(&self) -> String {
        self.inner.identity().to_string()
    }

    /// lib.rs, set_home: my server's address, fixed once set. ValueError for another one.
    fn set_home(&mut self, address: &str) -> PyResult<()> {
        self.inner.set_home(address).map_err(err)
    }

    #[getter]
    fn home(&self) -> Option<String> {
        self.inner.home().map(str::to_string)
    }

    /// The devices that still have the short name in this conversation.
    fn without_address<'py>(&self, py: Python<'py>, conversation: &[u8]) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        Ok(self.inner.without_address(conversation).map_err(err)?.iter().map(|k| PyBytes::new(py, k)).collect())
    }

    fn knowing_addresses<'py>(&self, py: Python<'py>, conversation: &[u8]) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        Ok(self.inner.knowing_addresses(conversation).map_err(err)?.iter().map(|k| PyBytes::new(py, k)).collect())
    }

    #[staticmethod]
    fn key_package_knows_addresses(key_package: &[u8]) -> PyResult<bool> {
        Core::key_package_knows_addresses(key_package).map_err(err)
    }

    /// -> the commit that gives this device its whole address there
    fn take_address<'py>(&mut self, py: Python<'py>, conversation: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.take_address(conversation).map_err(err)?))
    }

    fn identity_key<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.inner.identity_key())
    }

    fn key_packages<'py>(&self, py: Python<'py>, count: usize) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        Ok(self.inner.key_packages(count).map_err(err)?.iter().map(|k| PyBytes::new(py, k)).collect())
    }

    fn last_resort_key_package<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.last_resort_key_package().map_err(err)?))
    }

    /// The same two with the whole address, for people on other servers.
    fn key_packages_for_others<'py>(&self, py: Python<'py>, count: usize) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        Ok(self.inner.key_packages_for_others(count).map_err(err)?.iter().map(|k| PyBytes::new(py, k)).collect())
    }

    fn last_resort_key_package_for_others<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.last_resort_key_package_for_others().map_err(err)?))
    }

    /// start_conversation and add_members with people on other servers: [(„name@server“ it was asked for, key package)]
    fn start_conversation_with_others<'py>(&mut self, py: Python<'py>, key_packages: Vec<(String, Vec<u8>)>) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
        let started = self.inner.start_conversation_with_others(&key_packages).map_err(err)?;
        Ok((PyBytes::new(py, &started.conversation), PyBytes::new(py, &started.welcome)))
    }

    fn add_others<'py>(&mut self, py: Python<'py>, conversation: &[u8], key_packages: Vec<(String, Vec<u8>)>) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
        let started = self.inner.add_others(conversation, &key_packages).map_err(err)?;
        Ok((PyBytes::new(py, &started.conversation), PyBytes::new(py, &started.welcome)))
    }

    /// -> (user name, public signature key) of a claimed key package, its signature checked.
    #[staticmethod]
    fn key_package_owner<'py>(py: Python<'py>, key_package: &[u8]) -> PyResult<(String, Bound<'py, PyBytes>)> {
        let (identity, key) = Core::key_package_owner(key_package).map_err(err)?;
        Ok((identity, PyBytes::new(py, &key)))
    }

    /// The next entry of my list of devices, signed: exactly [devices] from now on.
    fn sign_devices<'py>(&self, py: Python<'py>, bekannt: Option<Known>, devices: Vec<Vec<u8>>) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.sign_devices(known(bekannt)?.as_ref(), &devices).map_err(err)?))
    }

    /// The same device without its conversations, for the backup (sicherung.rs).
    fn bare(&self) -> PyResult<Self> {
        Ok(Self { inner: self.inner.bare().map_err(err)? })
    }

    /// This device, out of a backup, hands over to [neu] (sicherung.rs): the signed packet.
    fn hand_over<'py>(&self, py: Python<'py>, neu: PyRef<'_, Device>, time: u64) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.hand_over(&neu.inner, time).map_err(err)?))
    }

    /// -> (commit, welcome): the device that came back in place of the old one.
    fn replace_device<'py>(&mut self, py: Python<'py>, conversation: &[u8], old: &[u8], package: &[u8], packet: &[u8]) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
        let s = self.inner.replace_device(conversation, old, package, packet).map_err(err)?;
        Ok((PyBytes::new(py, &s.conversation), PyBytes::new(py, &s.welcome)))
    }

    /// rollen.rs -> (administrators, everybody adds, everybody changes name and picture), or None: everybody may do everything.
    fn roles(&self, conversation: &[u8]) -> PyResult<Option<(Vec<String>, bool, bool)>> {
        Ok(self.inner.roles(conversation).map_err(err)?.map(|r| (r.admins, r.everybody_adds, r.everybody_names)))
    }

    fn knowing_roles<'py>(&self, py: Python<'py>, conversation: &[u8]) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        Ok(self.inner.knowing_roles(conversation).map_err(err)?.iter().map(|k| PyBytes::new(py, k)).collect())
    }

    fn key_package_knows_roles(&self, package: &[u8]) -> PyResult<bool> {
        self.inner.key_package_knows_roles(package).map_err(err)
    }

    fn renew_leaf<'py>(&mut self, py: Python<'py>, conversation: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.renew_leaf(conversation).map_err(err)?))
    }

    fn set_roles<'py>(&mut self, py: Python<'py>, conversation: &[u8], admins: Vec<String>, everybody_adds: bool, everybody_names: bool) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.set_roles(conversation, &admins, everybody_adds, everybody_names).map_err(err)?))
    }

    fn end_roles<'py>(&mut self, py: Python<'py>, conversation: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.end_roles(conversation).map_err(err)?))
    }

    fn goodbye<'py>(&self, py: Python<'py>, conversation: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.goodbye(conversation).map_err(err)?))
    }

    fn goodbye_of(&self, conversation: &[u8], goodbye: &[u8]) -> PyResult<Option<String>> {
        self.inner.goodbye_of(conversation, goodbye).map_err(err)
    }

    fn take_out<'py>(&mut self, py: Python<'py>, conversation: &[u8], goodbye: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.take_out(conversation, goodbye).map_err(err)?))
    }

    fn join_request<'py>(&self, py: Python<'py>, key: &[u8], value: &[u8], name: &str) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.join_request(key, value, name).map_err(err)?))
    }

    /// The conversation a packet belongs to, without decrypting it (to show „konnte nicht entschlüsselt werden“ there).
    #[staticmethod]
    fn conversation_of<'py>(py: Python<'py>, packet: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &Core::conversation_of(packet).map_err(err)?))
    }

    /// -> (conversation id, welcome)
    fn start_conversation<'py>(&mut self, py: Python<'py>, key_packages: Vec<Vec<u8>>) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
        let started = self.inner.start_conversation(&key_packages).map_err(err)?;
        Ok((PyBytes::new(py, &started.conversation), PyBytes::new(py, &started.welcome)))
    }

    fn join<'py>(&mut self, py: Python<'py>, welcome: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.join(welcome).map_err(err)?))
    }

    fn inviter<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.inner.inviter())
    }

    /// lib.rs, not_followed: which conversation the last join was about that said NotAllowed.
    fn not_followed<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.inner.not_followed())
    }

    fn encrypt<'py>(&mut self, py: Python<'py>, conversation: &[u8], payload: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.encrypt(conversation, payload).map_err(err)?))
    }

    fn update_keys<'py>(&mut self, py: Python<'py>, conversation: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.update_keys(conversation).map_err(err)?))
    }

    /// -> {"kind": "message", "conversation", "sender", "payload"} | {"kind": "changed", "conversation"}
    ///    | {"kind": "removed", "conversation", "sender"}
    fn receive<'py>(&mut self, py: Python<'py>, data: &[u8]) -> PyResult<Bound<'py, pyo3::types::PyDict>> {
        let out = pyo3::types::PyDict::new(py);
        match self.inner.receive(data).map_err(err)? {
            Received::Message { conversation, sender, key, payload } => {
                out.set_item("key", PyBytes::new(py, &key))?;
                out.set_item("kind", "message")?;
                out.set_item("conversation", PyBytes::new(py, &conversation))?;
                out.set_item("sender", sender)?;
                out.set_item("payload", PyBytes::new(py, &payload))?;
            }
            Received::Changed { conversation, by, key } => {
                out.set_item("key", PyBytes::new(py, &key))?;
                out.set_item("kind", "changed")?;
                out.set_item("conversation", PyBytes::new(py, &conversation))?;
                out.set_item("sender", by)?;
            }
            Received::Removed { conversation, by } => {
                out.set_item("kind", "removed")?;
                out.set_item("conversation", PyBytes::new(py, &conversation))?;
                out.set_item("sender", by)?;
            }
        }
        Ok(out)
    }

    /// -> (commit for the members so far, welcome for the new devices)
    fn add_members<'py>(&mut self, py: Python<'py>, conversation: &[u8], key_packages: Vec<Vec<u8>>) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
        let added = self.inner.add_members(conversation, &key_packages).map_err(err)?;
        Ok((PyBytes::new(py, &added.conversation), PyBytes::new(py, &added.welcome)))
    }

    /// -> (commit for everyone else, welcome for those devices)
    fn take_in_again<'py>(&mut self, py: Python<'py>, conversation: &[u8], signature_keys: Vec<Vec<u8>>, key_packages: Vec<Vec<u8>>) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
        let swapped = self.inner.take_in_again(conversation, &signature_keys, &key_packages).map_err(err)?;
        Ok((PyBytes::new(py, &swapped.conversation), PyBytes::new(py, &swapped.welcome)))
    }

    fn remove_members<'py>(&mut self, py: Python<'py>, conversation: &[u8], identities: Vec<String>) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.remove_members(conversation, &identities).map_err(err)?))
    }

    fn remove_device<'py>(&mut self, py: Python<'py>, conversation: &[u8], signature_key: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.remove_device(conversation, signature_key).map_err(err)?))
    }

    fn accept(&mut self, conversation: &[u8]) -> PyResult<()> {
        self.inner.accept(conversation).map_err(err)
    }

    fn withdraw(&mut self, conversation: &[u8]) -> PyResult<()> {
        self.inner.withdraw(conversation).map_err(err)
    }

    /// -> (list, epoch, access, next or None), see lib.rs
    #[allow(clippy::type_complexity)]
    fn turn<'py>(&self, py: Python<'py>, conversation: &[u8]) -> PyResult<(Bound<'py, PyBytes>, u64, Bound<'py, PyBytes>, Option<Bound<'py, PyBytes>>)> {
        let turn = self.inner.turn(conversation).map_err(err)?;
        Ok((PyBytes::new(py, &turn.list), turn.epoch, PyBytes::new(py, &turn.access), turn.next.map(|n| PyBytes::new(py, &n))))
    }

    /// -> (conversation, epoch, whether it changes the group) of a packet, without decrypting it
    #[staticmethod]
    fn about<'py>(py: Python<'py>, packet: &[u8]) -> PyResult<(Bound<'py, PyBytes>, u64, bool)> {
        let (conversation, epoch, change) = Core::about(packet).map_err(err)?;
        Ok((PyBytes::new(py, &conversation), epoch, change))
    }

    fn device_keys<'py>(&self, py: Python<'py>, conversation: &[u8], identity: &str) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        Ok(self.inner.device_keys(conversation, identity).map_err(err)?.iter().map(|k| PyBytes::new(py, k)).collect())
    }

    fn members(&self, conversation: &[u8]) -> PyResult<Vec<String>> {
        self.inner.members(conversation).map_err(err)
    }

    /// [(user, identity key), …] – one per device in the conversation.
    fn identities<'py>(&self, py: Python<'py>, conversation: &[u8]) -> PyResult<Vec<(String, Bound<'py, PyBytes>)>> {
        Ok(self.inner.identities(conversation).map_err(err)?.into_iter().map(|(u, k)| (u, PyBytes::new(py, &k))).collect())
    }

    fn conversations<'py>(&self, py: Python<'py>) -> Vec<Bound<'py, PyBytes>> {
        self.inner.conversations().iter().map(|c| PyBytes::new(py, c)).collect()
    }

    /// (epoch, key, [signature key, …]) for messages as sound.
    fn sound_key<'py>(&self, py: Python<'py>, conversation: &[u8]) -> PyResult<(u64, Bound<'py, PyBytes>, Vec<Bound<'py, PyBytes>>)> {
        let (epoch, key, devices) = self.inner.sound_key(conversation).map_err(err)?;
        Ok((epoch, PyBytes::new(py, &key), devices.iter().map(|d| PyBytes::new(py, d)).collect()))
    }

    /// [body] with this device's signature behind it, for a group's messages as sound.
    fn sound_sign<'py>(&self, py: Python<'py>, conversation: &[u8], epoch: u64, counter: u16, body: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.sound_sign(conversation, epoch, counter, body).map_err(err)?))
    }

    fn safety_code<'py>(&self, py: Python<'py>, conversation: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.safety_code(conversation).map_err(err)?))
    }
}

/// A link as sound: 16 bit mono at 48 kHz. (art, server, text, fingerprint)
#[pyfunction]
fn ton_senden<'py>(py: Python<'py>, art: u8, server: &str, text: &str, fp: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    crate::ton::sound(&crate::ton::Link { art, server: server.into(), text: text.into(), fp: fp.into() })
        .map(|pcm| PyBytes::new(py, &pcm))
        .ok_or_else(|| PyValueError::new_err("Das lässt sich nicht als Ton senden"))
}

#[pyclass]
struct TonEmpfaenger {
    inner: crate::ton::Listener,
}

#[pymethods]
impl TonEmpfaenger {
    #[new]
    fn new() -> PyResult<Self> {
        Ok(Self { inner: crate::ton::Listener::new().ok_or_else(|| PyValueError::new_err("Es wird schon gelauscht"))? })
    }

    /// The next piece of the microphone (16 bit mono, 48 kHz): (art, server, text, fingerprint) once a link was heard.
    fn hoeren(&mut self, py: Python<'_>, pcm: &[u8]) -> Option<(u8, String, String, Vec<u8>)> {
        py.detach(|| self.inner.hear(pcm)).map(|l| (l.art, l.server, l.text, l.fp))
    }
}

/// „Akustikkoppler“ (koppler.rs): one open screen. epochs: [(epoch, key, [signature key, …]), …], the newest first.
#[pyclass]
struct Koppler {
    inner: crate::koppler::Koppler,
    ear: Option<crate::ton::Listener>,
    receiving: bool,
}

#[pymethods]
impl Koppler {
    /// epochs: (number, key, devices, the conversation in a group, else None), the newest first.
    /// [ton] False: for another carrier (Bluetooth, light), then only the packet functions work.
    #[new]
    #[pyo3(signature = (epochs, me, ton = true))]
    #[allow(clippy::type_complexity)]
    fn new(epochs: Vec<(u64, Vec<u8>, Vec<Vec<u8>>, Option<Vec<u8>>)>, me: Vec<u8>, ton: bool) -> PyResult<Self> {
        let epochs = epochs.into_iter().map(|(epoch, key, devices, group)| crate::koppler::Epoch { epoch, key, devices, group }).collect();
        let ear = if ton { Some(crate::ton::Listener::new().ok_or_else(|| PyValueError::new_err("Es wird schon gelauscht"))?) } else { None };
        Ok(Self { inner: crate::koppler::Koppler::new(epochs, me), ear, receiving: false })
    }

    fn epoche(&self) -> Option<u64> {
        self.inner.epoch()
    }

    /// The message's sounds, one per part; uses up as many counters.
    fn senden<'py>(&self, py: Python<'py>, counter: u16, payload: &[u8]) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        self.inner.parts(counter, payload)
            .and_then(|parts| parts.iter().map(|p| crate::ton::tones(p).map(|pcm| PyBytes::new(py, &pcm))).collect())
            .ok_or_else(|| PyValueError::new_err("Zu lang für Töne"))
    }

    fn antwort<'py>(&self, py: Python<'py>, epoch: u64, device: &[u8], counter: u16, missing: u8) -> Option<Bound<'py, PyBytes>> {
        self.inner.answer(epoch, device, counter, missing).and_then(|p| crate::ton::tones(&p)).map(|pcm| PyBytes::new(py, &pcm))
    }

    /// The message's packets for any other carrier; the same counters, the same bytes.
    fn pakete<'py>(&self, py: Python<'py>, counter: u16, payload: &[u8]) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        self.inner.parts(counter, payload)
            .map(|parts| parts.iter().map(|p| PyBytes::new(py, p)).collect())
            .ok_or_else(|| PyValueError::new_err("Zu lang"))
    }

    fn antwort_paket<'py>(&self, py: Python<'py>, epoch: u64, device: &[u8], counter: u16, missing: u8) -> Option<Bound<'py, PyBytes>> {
        self.inner.answer(epoch, device, counter, missing).map(|p| PyBytes::new(py, &p))
    }

    /// A packet that came in another way than by sound: the same events as hoeren(), without „ton“.
    fn empfangen<'py>(&mut self, py: Python<'py>, packet: &[u8]) -> PyResult<Option<Bound<'py, PyAny>>> {
        self.inner.hear(packet).map(|h| event(py, h)).transpose()
    }

    /// [(epoch, 16 bytes)]: where to meet by radio in this quarter of an hour.
    fn treffpunkt<'py>(&self, py: Python<'py>, slot: u64) -> Vec<(u64, Bound<'py, PyBytes>)> {
        self.inner.meeting(slot).into_iter().map(|(epoch, id)| (epoch, PyBytes::new(py, &id))).collect()
    }

    fn fehlt(&self, epoch: u64, device: &[u8], counter: u16) -> Option<u8> {
        self.inner.missing(epoch, device, counter)
    }

    /// The next piece of the microphone: ("teil", epoch, device, counter, have, count, last) · ("nachricht", epoch, device,
    /// counter, payload) · ("antwort", epoch, counter, missing, device) · first of all ("ton", began) when a sound begins or is over
    fn hoeren<'py>(&mut self, py: Python<'py>, pcm: &[u8]) -> PyResult<Vec<Bound<'py, PyAny>>> {
        use crate::koppler::Heard;
        let Some(ear) = self.ear.as_mut() else { return Ok(Vec::new()) };
        let inner = &mut self.inner;
        let heard: Vec<Heard> = py.detach(|| ear.packets(pcm).iter().filter_map(|p| inner.hear(p)).collect());
        let mut out = Vec::new();
        if ear.receiving() != self.receiving {
            self.receiving = !self.receiving;
            out.push(("ton", self.receiving).into_pyobject(py)?.into_any());
        }
        for h in heard { out.push(event(py, h)?) }
        Ok(out)
    }
}

fn event<'py>(py: Python<'py>, heard: crate::koppler::Heard) -> PyResult<Bound<'py, PyAny>> {
    use crate::koppler::Heard;
    Ok(match heard {
        Heard::Part { epoch, device, counter, have, count, last } =>
            ("teil", epoch, PyBytes::new(py, &device), counter, have, count, last).into_pyobject(py)?.into_any(),
        Heard::Message { epoch, device, counter, payload } =>
            ("nachricht", epoch, PyBytes::new(py, &device), counter, PyBytes::new(py, &payload)).into_pyobject(py)?.into_any(),
        Heard::Answer { epoch, device, counter, missing } => ("antwort", epoch, counter, missing, PyBytes::new(py, &device)).into_pyobject(py)?.into_any(),
    })
}

/// „Rundruf“ (rundruf.rs): calls to everybody nearby, unencrypted. ton: with a microphone, one at a time.
#[pyclass]
struct Rundruf {
    gate: crate::rundruf::Gate,
    ear: Option<crate::ton::Listener>,
    receiving: bool,
    since: std::time::Instant,
}

#[pymethods]
impl Rundruf {
    #[classattr]
    const TEXT: usize = crate::rundruf::TEXT;

    #[new]
    fn new(ton: bool) -> PyResult<Self> {
        let ear = if ton { Some(crate::ton::Listener::new().ok_or_else(|| PyValueError::new_err("Es wird schon gelauscht"))?) } else { None };
        Ok(Self { gate: Default::default(), ear, receiving: false, since: std::time::Instant::now() })
    }

    /// The packet; None: nothing to say, or too long.
    fn senden<'py>(&mut self, py: Python<'py>, text: &str, nummer: u32) -> Option<Bound<'py, PyBytes>> {
        let packet = crate::rundruf::pack(text, nummer)?;
        self.gate.mine(&packet);
        Some(PyBytes::new(py, &packet))
    }

    /// The packet as sound, 16 bit mono at 48 kHz.
    #[staticmethod]
    fn klang<'py>(py: Python<'py>, packet: &[u8]) -> Option<Bound<'py, PyBytes>> {
        crate::ton::tones(packet).map(|pcm| PyBytes::new(py, &pcm))
    }

    /// The numbers read so far, and those a Rundruf before this one has read.
    fn gelesen(&self) -> Vec<u32> {
        self.gate.numbers()
    }

    fn kennt(&mut self, nummern: Vec<u32>) {
        self.gate.knows(&nummern)
    }

    /// ("ruf", text) · ("zuviel", "") · None: not one of ours or known already
    fn nehmen(&mut self, packet: &[u8]) -> Option<(&'static str, String)> {
        Some(match self.gate.take(packet, self.since.elapsed().as_millis() as u64)? {
            crate::rundruf::Taken::Call(text) => ("ruf", text),
            crate::rundruf::Taken::Flood => ("zuviel", String::new()),
        })
    }

    /// The next piece of the microphone: as above, and first ("ton", "an" or "") when a sound begins or is over.
    fn hoeren(&mut self, py: Python<'_>, pcm: &[u8]) -> Vec<(&'static str, String)> {
        let Some(ear) = self.ear.as_mut() else { return Vec::new() };
        let packets = py.detach(|| ear.packets(pcm));
        let mut out = Vec::new();
        if ear.receiving() != self.receiving {
            self.receiving = !self.receiving;
            out.push(("ton", if self.receiving { "an".into() } else { String::new() }));
        }
        out.extend(packets.iter().filter_map(|p| self.nehmen(p)).collect::<Vec<_>>());
        out
    }
}

/// Light (licht.rs): milliseconds of light and dark in turns, light first.
#[pyfunction]
fn blitze(packet: &[u8]) -> Vec<u16> {
    crate::licht::flashes(packet)
}

#[pyfunction]
fn morse(text: &str) -> Option<Vec<u16>> {
    crate::licht::morse(text)
}

/// What a camera sees; one picture after the other, always the same size.
#[pyclass]
struct Auge(crate::licht::Eye);

#[pymethods]
impl Auge {
    #[new]
    fn new(morse: bool) -> Self {
        Self(crate::licht::Eye::new(morse, crate::licht::COLUMNS))
    }

    /// What was measured since the last time, for looking into it.
    fn notizen(&mut self) -> Vec<String> {
        std::mem::take(&mut self.0.notes)
    }

    /// ("licht", on) · ("text", signs) · ("paket", [readings])
    fn bild<'py>(&mut self, py: Python<'py>, at: u64, luma: &[u8], stride: usize, width: usize, height: usize) -> PyResult<Vec<Bound<'py, PyAny>>> {
        use crate::licht::Seen;
        let eye = &mut self.0;
        let seen = py.detach(|| eye.picture(at, &crate::licht::grid(luma, stride, width, height)));
        seen.into_iter().map(|s| Ok(match s {
            Seen::Light(cell) => ("licht", cell.is_some()).into_pyobject(py)?.into_any(),
            Seen::Text(text) => ("text", text).into_pyobject(py)?.into_any(),
            Seen::Packet(readings) => ("paket", readings.iter().map(|r| PyBytes::new(py, r)).collect::<Vec<_>>()).into_pyobject(py)?.into_any(),
        })).collect()
    }
}

/// Morse as a tone (morseton.rs): milliseconds of tone and silence, and the sound of them.
#[pyfunction]
fn morse_zeiten(text: &str) -> Option<Vec<u16>> {
    crate::morseton::times(text)
}

#[pyfunction]
fn morse_klang<'py>(py: Python<'py>, times: Vec<u16>) -> Bound<'py, PyBytes> {
    PyBytes::new(py, &crate::morseton::sound(&times))
}

/// A Meshtastic radio on a serial line or TCP.
#[pyclass]
struct Funkgeraet(crate::mesh::Radio);

#[pymethods]
impl Funkgeraet {
    #[new]
    fn new(nonce: u32) -> Self {
        Self(crate::mesh::Radio::new(nonce))
    }

    fn hallo<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &crate::mesh::Radio::framed(&self.0.hello()))
    }

    #[staticmethod]
    fn ende<'py>(py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &crate::mesh::Radio::framed(&crate::mesh::Radio::bye()))
    }

    #[staticmethod]
    fn lebt<'py>(py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &crate::mesh::Radio::framed(&crate::mesh::Radio::alive()))
    }

    /// None: too long for one packet.
    fn senden<'py>(&mut self, py: Python<'py>, paket: &[u8], nummer: u32) -> Option<Bound<'py, PyBytes>> {
        self.0.send(paket, nummer).map(|m| PyBytes::new(py, &crate::mesh::Radio::framed(&m)))
    }

    /// ("bereit", region chosen) · ("paket", bytes) · ("gehört", None) · ("fehler", why)
    fn gelesen<'py>(&mut self, py: Python<'py>, daten: &[u8]) -> PyResult<Vec<Bound<'py, PyAny>>> {
        use crate::mesh::Seen;
        self.0.line(daten).into_iter().map(|s| match s {
            Seen::Ready(region) => ("bereit", region).into_pyobject(py).map(|t| t.into_any()),
            Seen::Packet(packet) => ("paket", PyBytes::new(py, &packet)).into_pyobject(py).map(|t| t.into_any()),
            Seen::Heard => ("gehört", py.None()).into_pyobject(py).map(|t| t.into_any()),
            Seen::Failed(why) => ("fehler", why).into_pyobject(py).map(|t| t.into_any()),
        }).collect()
    }
}

/// Listens to the microphone's samples, 16 bit mono at 48 kHz.
#[pyclass]
struct MorseOhr(crate::morseton::Ear);

#[pymethods]
impl MorseOhr {
    #[new]
    fn new() -> Self {
        Self(crate::morseton::Ear::new())
    }

    /// ("licht", on): somebody sends, or no longer · ("text", signs)
    fn hoeren<'py>(&mut self, py: Python<'py>, pcm: &[u8]) -> PyResult<Vec<Bound<'py, PyAny>>> {
        use crate::licht::Seen;
        let ear = &mut self.0;
        py.detach(|| ear.hear(pcm)).into_iter().filter_map(|s| match s {
            Seen::Light(on) => Some(("licht", on.is_some()).into_pyobject(py).map(|t| t.into_any())),
            Seen::Text(text) => Some(("text", text).into_pyobject(py).map(|t| t.into_any())),
            Seen::Packet(_) => None,
        }).collect()
    }
}

/// What is known of a person's list of devices (geraete.rs): (account, number, last, name, devices).
type Known = (Vec<u8>, u32, Vec<u8>, String, Vec<Vec<u8>>);

fn known(k: Option<Known>) -> PyResult<Option<crate::geraete::Known>> {
    k.map(|(account, number, last, name, devices)| {
        let hash = |h: Vec<u8>| h.try_into().map_err(|_| PyValueError::new_err("Prüfsumme muss 32 Bytes haben"));
        Ok(crate::geraete::Known { account: hash(account)?, number, last: hash(last)?, name, devices })
    }).transpose()
}

/// The backup (sicherung.rs). ValueError: not one, altered or the wrong code. OSError: the storage.
fn kept(e: crate::datei::FileError) -> PyErr {
    match e {
        crate::datei::FileError::Altered => PyValueError::new_err("Sicherung verändert oder falscher Code"),
        crate::datei::FileError::Storage(why) => pyo3::exceptions::PyOSError::new_err(why),
    }
}

fn salt(bytes: &[u8]) -> PyResult<[u8; 16]> {
    bytes.try_into().map_err(|_| PyValueError::new_err("Salz muss 16 Bytes haben"))
}

#[pyclass]
struct SicherungSchreiben {
    inner: Option<crate::sicherung::Writer>,
}

#[pymethods]
impl SicherungSchreiben {
    #[new]
    fn new(ziel: &str, schluessel: &[u8], salz: &[u8]) -> PyResult<Self> {
        let out = std::fs::File::create(ziel)?;
        Ok(Self { inner: Some(crate::sicherung::Writer::new(out, &key(schluessel)?, &salt(salz)?).map_err(kept)?) })
    }

    fn dazu(&mut self, py: Python<'_>, kopf: &str, daten: &[u8]) -> PyResult<()> {
        let inner = self.inner.as_mut().ok_or_else(|| PyValueError::new_err("fertig"))?;
        py.detach(|| inner.add(kopf, daten)).map_err(kept)
    }

    fn datei(&mut self, py: Python<'_>, kopf: &str, quelle: &str) -> PyResult<()> {
        let inner = self.inner.as_mut().ok_or_else(|| PyValueError::new_err("fertig"))?;
        py.detach(|| inner.add_file(kopf, quelle.as_ref())).map_err(kept)
    }

    fn fertig(&mut self, py: Python<'_>) -> PyResult<()> {
        let inner = self.inner.take().ok_or_else(|| PyValueError::new_err("fertig"))?;
        py.detach(|| inner.finish()).map_err(kept)
    }
}

#[pyclass]
struct SicherungLesen {
    inner: crate::sicherung::Reader,
}

#[pymethods]
impl SicherungLesen {
    /// Checks the whole file.
    #[new]
    fn new(py: Python<'_>, quelle: &str, schluessel: &[u8]) -> PyResult<Self> {
        let (input, key) = (std::fs::File::open(quelle)?, key(schluessel)?);
        Ok(Self { inner: py.detach(|| crate::sicherung::Reader::new(input, &key)).map_err(kept)? })
    }

    /// -> [(head, size)]
    fn teile(&self) -> Vec<(String, u64)> {
        self.inner.parts()
    }

    fn lies<'py>(&mut self, py: Python<'py>, teil: usize) -> PyResult<Bound<'py, PyBytes>> {
        let data = py.detach(|| self.inner.read(teil)).map_err(kept)?;
        Ok(PyBytes::new(py, &data))
    }

    fn lies_in(&mut self, py: Python<'_>, teil: usize, ziel: &str) -> PyResult<()> {
        py.detach(|| self.inner.read_into(teil, ziel.as_ref())).map_err(kept)
    }
}

#[pyfunction]
fn sicherung_code() -> PyResult<String> {
    crate::sicherung::new_code().map_err(kept)
}

#[pyfunction]
fn sicherung_salz<'py>(py: Python<'py>, quelle: Option<&str>) -> PyResult<Bound<'py, PyBytes>> {
    let salt = match quelle {
        Some(path) => crate::sicherung::salt_of(&mut std::fs::File::open(path)?),
        None => crate::sicherung::new_salt(),
    };
    Ok(PyBytes::new(py, &salt.map_err(kept)?))
}

#[pyfunction]
fn sicherung_schluessel<'py>(py: Python<'py>, code: &str, salz: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    let salz = salt(salz)?;
    Ok(PyBytes::new(py, &py.detach(|| crate::sicherung::key_of(code, &salz)).map_err(kept)?))
}

/// -> (old key, new key, time, key packages)
#[pyfunction]
fn rueckkehr_pruefen<'py>(py: Python<'py>, paket: &[u8]) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>, u64, Vec<Bound<'py, PyBytes>>)> {
    let r = crate::sicherung::check_return(paket).map_err(err)?;
    Ok((PyBytes::new(py, &r.old), PyBytes::new(py, &r.new), r.time, r.packages.iter().map(|p| PyBytes::new(py, p)).collect()))
}

/// Entries of a person's list, checked: what is known then. ValueError: not a list of hers. LookupError: „widerspruch“, „unverbuergt“.
#[pyfunction]
fn geraete_pruefen<'py>(py: Python<'py>, name: &str, bekannt: Option<Known>, eintraege: Vec<Vec<u8>>, getroffen: Vec<Vec<u8>>)
    -> PyResult<(Bound<'py, PyBytes>, u32, Bound<'py, PyBytes>, String, Vec<Bound<'py, PyBytes>>)> {
    let k = crate::geraete::check(name, known(bekannt)?.as_ref(), &eintraege, &getroffen).map_err(err)?;
    Ok((PyBytes::new(py, &k.account), k.number, PyBytes::new(py, &k.last), k.name, k.devices.iter().map(|d| PyBytes::new(py, d)).collect()))
}

/// Asking somebody on another server (anfrage.rs): -> (private, public)
#[pyfunction]
fn anfrage_schluessel<'py>(py: Python<'py>) -> PyResult<(Bound<'py, PyBytes>, Bound<'py, PyBytes>)> {
    let (private, public) = crate::anfrage::new_key().map_err(err)?;
    Ok((PyBytes::new(py, &private), PyBytes::new(py, &public)))
}

#[pyfunction]
fn anfrage_verschliessen<'py>(py: Python<'py>, public: &[u8], to: &str, plain: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    Ok(PyBytes::new(py, &crate::anfrage::seal(public, to, plain).map_err(err)?))
}

#[pyfunction]
fn anfrage_oeffnen<'py>(py: Python<'py>, private: &[u8], to: &str, sealed: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    Ok(PyBytes::new(py, &crate::anfrage::open(private, to, sealed).map_err(err)?))
}

/// rollen.rs -> the device that asks
#[pyfunction]
fn join_request_by<'py>(py: Python<'py>, request: &[u8], key: &[u8], value: &[u8], name: &str) -> PyResult<Bound<'py, PyBytes>> {
    Ok(PyBytes::new(py, &crate::rollen::join_request_by(request, key, value, name).map_err(err)?))
}

#[pymodule]
fn lichat_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Device>()?;
    m.add_function(wrap_pyfunction!(join_request_by, m)?)?;
    m.add("NotAllowed", m.py().get_type::<NotAllowed>())?;
    m.add_class::<TonEmpfaenger>()?;
    m.add_class::<Koppler>()?;
    m.add_class::<Auge>()?;
    m.add_class::<MorseOhr>()?;
    m.add_class::<Funkgeraet>()?;
    m.add_class::<Rundruf>()?;
    m.add_class::<SicherungSchreiben>()?;
    m.add_class::<SicherungLesen>()?;
    m.add_function(wrap_pyfunction!(morse_zeiten, m)?)?;
    m.add_function(wrap_pyfunction!(morse_klang, m)?)?;
    m.add_function(wrap_pyfunction!(blitze, m)?)?;
    m.add_function(wrap_pyfunction!(morse, m)?)?;
    m.add_function(wrap_pyfunction!(ton_senden, m)?)?;
    m.add_function(wrap_pyfunction!(geraete_pruefen, m)?)?;
    m.add_function(wrap_pyfunction!(sicherung_code, m)?)?;
    m.add_function(wrap_pyfunction!(sicherung_salz, m)?)?;
    m.add_function(wrap_pyfunction!(sicherung_schluessel, m)?)?;
    m.add_function(wrap_pyfunction!(rueckkehr_pruefen, m)?)?;
    m.add_function(wrap_pyfunction!(anfrage_schluessel, m)?)?;
    m.add_function(wrap_pyfunction!(anfrage_verschliessen, m)?)?;
    m.add_function(wrap_pyfunction!(anfrage_oeffnen, m)?)?;
    Ok(())
}
