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

    fn conversations<'py>(&self, py: Python<'py>) -> Vec<Bound<'py, PyBytes>> {
        self.inner.conversations().iter().map(|c| PyBytes::new(py, c)).collect()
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

#[pymodule]
fn lichat_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Device>()?;
    m.add_class::<TonEmpfaenger>()?;
    m.add_function(wrap_pyfunction!(ton_senden, m)?)?;
    Ok(())
}
