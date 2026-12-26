//! The core for Python (Ubuntu app, lichat-cli): `import lichat_core`. Bytes in, bytes out; errors as ValueError.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::{Device as Core, Error, Received};

fn err(e: Error) -> PyErr {
    PyValueError::new_err(e.to_string())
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

    fn identity_key<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.inner.identity_key())
    }

    fn key_packages<'py>(&self, py: Python<'py>, count: usize) -> PyResult<Vec<Bound<'py, PyBytes>>> {
        Ok(self.inner.key_packages(count).map_err(err)?.iter().map(|k| PyBytes::new(py, k)).collect())
    }

    fn last_resort_key_package<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyBytes>> {
        Ok(PyBytes::new(py, &self.inner.last_resort_key_package().map_err(err)?))
    }

    /// -> (user name, public signature key) of a claimed key package, its signature checked.
    #[staticmethod]
    fn key_package_owner<'py>(py: Python<'py>, key_package: &[u8]) -> PyResult<(String, Bound<'py, PyBytes>)> {
        let (identity, key) = Core::key_package_owner(key_package).map_err(err)?;
        Ok((identity, PyBytes::new(py, &key)))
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
            Received::Message { conversation, sender, payload } => {
                out.set_item("kind", "message")?;
                out.set_item("conversation", PyBytes::new(py, &conversation))?;
                out.set_item("sender", sender)?;
                out.set_item("payload", PyBytes::new(py, &payload))?;
            }
            Received::Changed { conversation, by } => {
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
    /// [ton] False: for another carrier (Bluetooth, light), then only the packet functions work.
    #[new]
    #[pyo3(signature = (epochs, me, ton = true))]
    fn new(epochs: Vec<(u64, Vec<u8>, Vec<Vec<u8>>)>, me: Vec<u8>, ton: bool) -> PyResult<Self> {
        let epochs = epochs.into_iter().map(|(epoch, key, devices)| crate::koppler::Epoch { epoch, key, devices }).collect();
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
    /// counter, payload) · ("antwort", epoch, counter, missing) · first of all ("ton", began) when a sound begins or is over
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
        Heard::Answer { epoch, counter, missing } => ("antwort", epoch, counter, missing).into_pyobject(py)?.into_any(),
    })
}

#[pymodule]
fn lichat_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Device>()?;
    m.add_class::<TonEmpfaenger>()?;
    m.add_class::<Koppler>()?;
    m.add_function(wrap_pyfunction!(ton_senden, m)?)?;
    Ok(())
}
