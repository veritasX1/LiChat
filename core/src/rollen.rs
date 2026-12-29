//! Who may change a group (docs/GRUPPEN.md): administrators and what the others may do. It stands in the group's own state (GroupContext),
//! so everybody has the same in the same epoch; every device checks every change against it before taking it over – my own ones, too.
//!
//! 1 version · 1 flags (1 everybody adds, 2 everybody changes name and picture) · 1 count · per administrator 2 length + name as it stands in
//! the group · what proves the change that wrote this (1 kind + the proof, or nothing).

use openmls::group::{MlsGroup, StagedCommit};
use openmls::prelude::{
    tls_codec::Serialize as _, Capabilities, Extension, ExtensionType, Extensions, GroupContext, KeyPackage, LeafNodeIndex, RequiredCapabilitiesExtension, SignatureScheme, UnknownExtension,
};
use openmls_rust_crypto::OpenMlsRustCrypto;
use openmls_traits::{crypto::OpenMlsCrypto, signatures::Signer, OpenMlsProvider};

use crate::{mixed, mls, raw_name, same_person, shown, sicherung, Device, Error, Started};

/// In a leaf's capabilities: „this app knows roles“; in the group's state: the roles themselves.
pub(crate) const ROLES: ExtensionType = ExtensionType::Unknown(NUMBER);
const NUMBER: u16 = 0xF1AE;
const VERSION: u8 = 1;
const EVERYBODY_ADDS: u8 = 1;
const EVERYBODY_NAMES: u8 = 2;
const GOODBYE: u8 = 1;
const RETURN: u8 = 2;
const DOMAIN: &[u8] = b"lichat gehen\0";
const JOIN: &[u8] = b"lichat beitritt\0";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Roles {
    /// Never none, and each of them in the group.
    pub admins: Vec<String>,
    pub everybody_adds: bool,
    pub everybody_names: bool,
    proof: Vec<u8>,
}

impl Roles {
    fn write(&self) -> Result<Vec<u8>, Error> {
        let bad = |_| Error::Malformed("Rollen".into());
        let flags = if self.everybody_adds { EVERYBODY_ADDS } else { 0 } | if self.everybody_names { EVERYBODY_NAMES } else { 0 };
        let mut out = vec![VERSION, flags, u8::try_from(self.admins.len()).map_err(bad)?];
        for name in &self.admins {
            out.extend(u16::try_from(name.len()).map_err(bad)?.to_be_bytes());
            out.extend(name.as_bytes());
        }
        out.extend(&self.proof);
        Ok(out)
    }

    fn read(bytes: &[u8]) -> Option<Self> {
        let (head, mut rest) = bytes.split_at_checked(3)?;
        if head[0] != VERSION || head[1] & !(EVERYBODY_ADDS | EVERYBODY_NAMES) != 0 {
            return None;
        }
        let mut admins = Vec::new();
        for _ in 0..head[2] {
            let (length, after) = rest.split_at_checked(2)?;
            let (name, after) = after.split_at_checked(u16::from_be_bytes(length.try_into().ok()?) as usize)?;
            admins.push(String::from_utf8(name.to_vec()).ok()?);
            rest = after;
        }
        Some(Self { admins, everybody_adds: head[1] & EVERYBODY_ADDS != 0, everybody_names: head[1] & EVERYBODY_NAMES != 0, proof: rest.to_vec() })
    }

    fn is_admin(&self, name: &str) -> bool {
        self.admins.iter().any(|a| same(a, name))
    }

    /// As they are called in the group now, without those who are not in it. An address may have come behind a name since.
    fn admins_among<'a>(&self, names: impl Iterator<Item = &'a str> + Clone) -> Vec<String> {
        self.admins.iter().filter_map(|a| names.clone().find(|n| same(a, n)).map(str::to_string)).collect()
    }
}

fn same(a: &str, b: &str) -> bool {
    same_person(a.as_bytes(), b.as_bytes()) || same_person(b.as_bytes(), a.as_bytes())
}

/// Roles in a group's state; Err: something that is none.
fn of(extensions: &Extensions<GroupContext>) -> Result<Option<Roles>, ()> {
    extensions.unknown(NUMBER).map(|e| Roles::read(&e.0).ok_or(())).transpose()
}

fn needed() -> RequiredCapabilitiesExtension {
    RequiredCapabilitiesExtension::new(&[ROLES], &[], &[])
}

fn with(extensions: &Extensions<GroupContext>, roles: Option<&Roles>) -> Result<Extensions<GroupContext>, Error> {
    let mut new = extensions.clone();
    match roles {
        Some(roles) => {
            new.add_or_replace(Extension::RequiredCapabilities(needed())).map_err(mls)?;
            new.add_or_replace(Extension::Unknown(NUMBER, UnknownExtension(roles.write()?))).map_err(mls)?;
        }
        None => {
            new.remove(ExtensionType::RequiredCapabilities);
            new.remove(ROLES);
        }
    }
    Ok(new)
}

pub(crate) fn knows(capabilities: &Capabilities) -> bool {
    capabilities.extensions().contains(&ROLES)
}

#[derive(Clone)]
struct Leaf {
    index: Option<LeafNodeIndex>,
    name: String,
    key: Vec<u8>,
    hpke: Vec<u8>,
    knows: bool,
}

fn leaves(group: &MlsGroup) -> Vec<Leaf> {
    group.treesync().full_leaves().map(|(index, leaf)| Leaf {
        index: Some(index), name: raw_name(leaf.credential()).unwrap_or_default(), key: leaf.signature_key().as_slice().to_vec(),
        hpke: leaf.encryption_key().tls_serialize_detached().unwrap_or_default(), knows: knows(leaf.capabilities()),
    }).collect()
}

/// What a goodbye is signed over: this group, and the leaf's own key of the moment. Whoever is taken in again has another one, and an old
/// goodbye says nothing any more.
fn goodbye_text(group: &MlsGroup, leaf: &Leaf) -> Vec<u8> {
    [DOMAIN, group.group_id().as_slice(), &leaf.hpke].concat()
}

/// Whose goodbye it is: 32 key · 64 signature.
fn who_leaves(group: &MlsGroup, there: &[Leaf], goodbye: &[u8]) -> Option<String> {
    let (key, signature) = goodbye.split_at_checked(32).filter(|(_, s)| s.len() == 64)?;
    let leaf = there.iter().find(|l| l.key == key)?;
    OpenMlsRustCrypto::default().crypto().verify_signature(SignatureScheme::ED25519, &goodbye_text(group, leaf), key, signature).ok()?;
    Some(leaf.name.clone())
}

/// „Take me in“ over a group's link is signed by the device that asks: name and fingerprint are known to every contact of that person, and
/// somebody could ask in their place. [key], [value]: of the link.
fn join_text(key: &[u8], value: &[u8], name: &str) -> Vec<u8> {
    [JOIN, &(key.len() as u16).to_be_bytes(), key, &(value.len() as u16).to_be_bytes(), value, name.as_bytes()].concat()
}

/// The device whose signature that is, for its owner's list – or an error.
pub fn join_request_by(request: &[u8], key: &[u8], value: &[u8], name: &str) -> Result<Vec<u8>, Error> {
    let odd = || Error::Malformed("Bitte um Aufnahme".into());
    let (device, signature) = request.split_at_checked(32).filter(|(_, s)| s.len() == 64).ok_or_else(odd)?;
    OpenMlsRustCrypto::default().crypto().verify_signature(SignatureScheme::ED25519, &join_text(key, value, name), device, signature).map_err(|_| odd())?;
    Ok(device.to_vec())
}

/// Roles as every honest change leaves them: somebody has them, once each, everybody named is there, and every app there knows them.
fn whole(is: &Roles, there: &[Leaf], home: Option<&str>) -> bool {
    let twice = is.admins.iter().enumerate().any(|(i, a)| is.admins[..i].iter().any(|b| same(a, b)));
    let names: Vec<String> = there.iter().map(|l| l.name.clone()).chain(is.admins.iter().cloned()).collect();
    // a short name in the list beside another server's address could be anybody's
    !is.admins.is_empty() && !twice && is.admins.iter().all(|a| there.iter().any(|l| same(a, &l.name))) && there.iter().all(|l| l.knows) && !mixed(home, &names)
}

/// The same for a group this device is let into: nobody there was asked by this device before.
pub(crate) fn sound(group: &MlsGroup, home: Option<&str>) -> bool {
    match of(group.extensions()) {
        Ok(None) => true,
        Ok(Some(is)) => group.extensions().required_capabilities() == Some(&needed()) && whole(&is, &leaves(group), home),
        Err(()) => false,
    }
}

fn others(extensions: &Extensions<GroupContext>, roles: bool) -> Vec<Extension> {
    extensions.iter().filter(|e| !(roles && matches!(e.extension_type(), ExtensionType::RequiredCapabilities | ROLES))).cloned().collect()
}

/// What this device knew of a conversation before it is taken in again. It has not seen the changes since, so it cannot check each of them.
pub(crate) struct Earlier {
    roles: Result<Option<Roles>, ()>,
    there: Vec<Leaf>,
    extensions: Extensions<GroupContext>,
    me: Option<String>,
    active: bool,
}

impl Earlier {
    pub(crate) fn of(group: &MlsGroup) -> Self {
        let there = leaves(group);
        let me = there.iter().find(|l| l.index == Some(group.own_leaf_index())).map(|l| l.name.clone());
        Self { roles: of(group.extensions()), there, extensions: group.extensions().clone(), me, active: group.is_active() }
    }

    /// Whose device that was.
    pub(crate) fn person(&self, key: &[u8]) -> Option<String> {
        self.there.iter().find(|l| l.key == key).map(|l| l.name.clone())
    }

    /// May it go on as [group], let in by [sender]? An administrator of then and my own devices may have changed anything. From anybody else only
    /// what they could have done alone: what others did in between, rightly or not, cannot be told apart – an administrator takes me in then.
    pub(crate) fn follows(&self, group: &MlsGroup, sender: &[u8]) -> bool {
        let (Ok(was), Ok(is), Some(who)) = (&self.roles, of(group.extensions()), self.person(sender)) else { return false };
        if others(&self.extensions, was.is_some()) != others(group.extensions(), is.is_some()) {
            return false;
        }
        // everybody might do everything – or I was no longer in it, and this is an invitation like any other
        let Some(was) = was.as_ref().filter(|_| self.active) else { return true };
        if was.is_admin(&who) || self.me.as_ref().is_some_and(|me| same(me, &who)) {
            return true;
        }
        let Some(is) = is else { return false };
        let now = leaves(group);
        let (has, mine) = (|all: &[Leaf], l: &Leaf| all.iter().any(|o| o.key == l.key && same(&o.name, &l.name)), |l: &Leaf| same(&l.name, &who));
        is.everybody_adds == was.everybody_adds && is.everybody_names == was.everybody_names
            && is.admins.len() == was.admins.len() && was.admins.iter().all(|a| is.is_admin(a))
            && self.there.iter().all(|l| mine(l) || has(&now, l))
            && now.iter().all(|l| mine(l) || has(&self.there, l) || was.everybody_adds && !self.there.iter().any(|o| same(&o.name, &l.name)))
    }
}

/// May the member at [by] make this change? With the roles of the epoch before it.
pub(crate) fn allowed(group: &MlsGroup, home: Option<&str>, by: LeafNodeIndex, change: &StagedCommit) -> bool {
    let (old, new) = (group.extensions(), change.group_context().extensions());
    let (Ok(was), Ok(is)) = (of(old), of(new)) else { return false };
    // nothing else in the group's state changes, ever
    if others(old, was.is_some()) != others(new, is.is_some()) || is.is_some() && new.required_capabilities() != Some(&needed()) {
        return false;
    }
    if was.is_none() && is.is_none() {
        return true;
    }
    let before = leaves(group);
    let Some(me) = before.iter().find(|l| l.index == Some(by)).cloned() else { return false };
    let gone: Vec<LeafNodeIndex> = change.remove_proposals().map(|p| p.remove_proposal().removed()).collect();
    let (removed, mut after): (Vec<Leaf>, Vec<Leaf>) = before.iter().cloned().partition(|l| l.index.is_some_and(|i| gone.contains(&i)));
    if let Some(leaf) = change.update_path_leaf_node() {
        for l in after.iter_mut().filter(|l| l.index == Some(by)) {
            (l.name, l.knows) = (raw_name(leaf.credential()).unwrap_or_default(), knows(leaf.capabilities()));
        }
    }
    let added: Vec<Leaf> = change.add_proposals().map(|p| new_leaf(p.add_proposal().key_package())).collect();
    after.extend(added.iter().cloned());

    if is.as_ref().is_some_and(|is| !whole(is, &after, home)) {
        return false;
    }
    let (was, is) = match (was, is) {
        // everybody may do everything there, this too; whoever does it is one of them
        (None, Some(is)) => return removed.is_empty() && added.is_empty() && is.proof.is_empty() && is.is_admin(&me.name),
        (Some(was), None) => return removed.is_empty() && added.is_empty() && was.is_admin(&me.name),
        (Some(was), Some(is)) => (was, is),
        (None, None) => return true,
    };
    let new_proof = (is.proof != was.proof).then_some(&is.proof[..]).filter(|p| !p.is_empty());
    let (mut leaving, mut returning) = (None, None);
    if let Some(proof) = new_proof {
        match proof.split_first() {
            Some((&GOODBYE, goodbye)) => leaving = who_leaves(group, &before, goodbye),
            Some((&RETURN, packet)) => returning = sicherung::check_return(packet).ok(),
            _ => {}
        }
        if leaving.is_none() && returning.is_none() {
            return false;
        }
    }
    if was.is_admin(&me.name) {
        return true;
    }
    // Everybody else: only what follows from who left.
    let still = was.admins_among(after.iter().map(|l| l.name.as_str()));
    if is.everybody_adds != was.everybody_adds || is.everybody_names != was.everybody_names || is.admins.len() != still.len()
        || !is.admins.iter().zip(&still).all(|(a, b)| a == b || same_person(a.as_bytes(), b.as_bytes()))
    {
        return false;
    }
    let mine = |l: &Leaf| same(&l.name, &me.name);
    let swapped = |out: &Leaf, new: &Leaf| same(&out.name, &new.name)
        && (out.key == new.key || returning.as_ref().is_some_and(|r| r.old == out.key && r.new == new.key));
    let left = |l: &Leaf| leaving.as_ref().is_some_and(|who| same(who, &l.name)) && !after.iter().any(|a| same(&a.name, &l.name));
    removed.iter().all(|l| mine(l) || left(l) || added.iter().any(|n| swapped(l, n)))
        && added.iter().all(|n| mine(n) || removed.iter().any(|l| swapped(l, n))
            || was.everybody_adds && !before.iter().any(|l| same(&l.name, &n.name)))
}

fn new_leaf(package: &KeyPackage) -> Leaf {
    let leaf = package.leaf_node();
    Leaf { index: None, name: raw_name(leaf.credential()).unwrap_or_default(), key: leaf.signature_key().as_slice().to_vec(),
           hpke: leaf.encryption_key().tls_serialize_detached().unwrap_or_default(), knows: knows(leaf.capabilities()) }
}

impl Device {
    /// The roles in a conversation, with the names as they are shown here; None: everybody may do everything.
    pub fn roles(&self, conversation: &[u8]) -> Result<Option<Roles>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let roles = of(group.extensions()).map_err(|_| Error::Malformed("Rollen".into()))?;
        Ok(roles.map(|mut r| {
            r.admins = r.admins_among(leaves(group).iter().map(|l| l.name.as_str())).iter().map(|n| shown(self.home.as_deref(), n)).collect();
            r
        }))
    }

    /// The devices in a conversation that know roles. Only when all do there can be some.
    pub fn knowing_roles(&self, conversation: &[u8]) -> Result<Vec<Vec<u8>>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        Ok(leaves(group).into_iter().filter(|l| l.knows).map(|l| l.key).collect())
    }

    /// Whether the device a claimed key package belongs to knows roles.
    pub fn key_package_knows_roles(&self, bytes: &[u8]) -> Result<bool, Error> {
        Ok(knows(self.check_package(bytes)?.0.leaf_node().capabilities()))
    }

    /// This device says in a conversation from before that it knows roles: new keys, and a leaf that says so.
    pub fn renew_leaf(&mut self, conversation: &[u8]) -> Result<Vec<u8>, Error> {
        let abilities = self.abilities(&[]);
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let parameters = openmls::prelude::LeafNodeParameters::builder().with_capabilities(abilities).build();
        let bundle = group.self_update(&self.provider, &self.signer, parameters).map_err(mls)?;
        let commit = bundle.commit().tls_serialize_detached().map_err(mls)?;
        self.permitted(conversation, commit)
    }

    /// Sets who the administrators are (names as shown here) and what everybody may do.
    pub fn set_roles(&mut self, conversation: &[u8], admins: &[String], everybody_adds: bool, everybody_names: bool) -> Result<Vec<u8>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let there = leaves(group);
        let mut names: Vec<String> = Vec::new();
        for admin in admins {
            let leaf = there.iter().find(|l| shown(self.home.as_deref(), &l.name) == *admin).ok_or_else(|| Error::Malformed("nicht im Gespräch".into()))?;
            if !names.contains(&leaf.name) {
                names.push(leaf.name.clone());
            }
        }
        let extensions = with(group.extensions(), Some(&Roles { admins: names, everybody_adds, everybody_names, proof: Vec::new() }))?;
        self.change(conversation, &[], &[], extensions).map(|s| s.conversation)
    }

    /// No roles any more: everybody may do everything.
    pub fn end_roles(&mut self, conversation: &[u8]) -> Result<Vec<u8>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let extensions = with(group.extensions(), None)?;
        self.change(conversation, &[], &[], extensions).map(|s| s.conversation)
    }

    /// „I am leaving this conversation, with all my devices“, signed: with it everybody there can take me out ([`Device::take_out`]).
    pub fn goodbye(&self, conversation: &[u8]) -> Result<Vec<u8>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let own = leaves(group).into_iter().find(|l| l.index == Some(group.own_leaf_index())).ok_or(Error::UnknownConversation)?;
        Ok([self.identity_key(), self.signer.sign(&goodbye_text(group, &own)).map_err(mls)?].concat())
    }

    /// 32 key · 64 signature: this device asks for [name] over the link with that [key] and [value].
    pub fn join_request(&self, key: &[u8], value: &[u8], name: &str) -> Result<Vec<u8>, Error> {
        Ok([self.identity_key(), self.signer.sign(&join_text(key, value, name)).map_err(mls)?].concat())
    }

    /// Whose goodbye that is, as shown here; None: nobody's that is there now.
    pub fn goodbye_of(&self, conversation: &[u8], goodbye: &[u8]) -> Result<Option<String>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        Ok(who_leaves(group, &leaves(group), goodbye).map(|n| shown(self.home.as_deref(), &n)))
    }

    /// Takes whoever said that goodbye out, every device of theirs. In a conversation without roles, too.
    pub fn take_out(&mut self, conversation: &[u8], goodbye: &[u8]) -> Result<Vec<u8>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let there = leaves(group);
        let who = who_leaves(group, &there, goodbye).ok_or_else(|| Error::Malformed("Abschied".into()))?;
        let own = group.own_leaf_index();
        let gone: Vec<LeafNodeIndex> = there.iter().filter(|l| same(&l.name, &who)).filter_map(|l| l.index).collect();
        if gone.contains(&own) {
            return Err(Error::Malformed("das bin ich".into()));
        }
        self.leave_out(conversation, &gone, &[&[GOODBYE], goodbye].concat())
    }

    /// The change that takes these leaves out, and out of the administrators.
    pub(crate) fn leave_out(&mut self, conversation: &[u8], gone: &[LeafNodeIndex], proof: &[u8]) -> Result<Vec<u8>, Error> {
        if let Some(extensions) = self.roles_after(conversation, gone, &[], proof)? {
            return self.change(conversation, &[], gone, extensions).map(|s| s.conversation);
        }
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let (commit, _welcome, _info) = group.remove_members(&self.provider, &self.signer, gone).map_err(mls)?;
        let commit = commit.tls_serialize_detached().map_err(mls)?;
        self.permitted(conversation, commit)
    }

    /// These leaves out and as many new ones in.
    pub(crate) fn swap(&mut self, conversation: &[u8], gone: &[LeafNodeIndex], new: &[KeyPackage], returning: &[u8]) -> Result<Started, Error> {
        let proof = if returning.is_empty() { Vec::new() } else { [&[RETURN], returning].concat() };
        if let Some(extensions) = self.roles_after(conversation, gone, new, &proof)? {
            return self.change(conversation, new, gone, extensions);
        }
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let swapped = group.swap_members(&self.provider, &self.signer, gone, new).map_err(mls)?;
        let welcome = swapped.welcome.tls_serialize_detached().map_err(mls)?;
        let commit = swapped.commit.tls_serialize_detached().map_err(mls)?;
        Ok(Started { conversation: self.permitted(conversation, commit)?, welcome })
    }

    pub(crate) fn let_in(&mut self, conversation: &[u8], new: &[KeyPackage]) -> Result<Started, Error> {
        if let Some(extensions) = self.roles_after(conversation, &[], new, &[])? {
            return self.change(conversation, new, &[], extensions);
        }
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let (commit, welcome, _info) = group.add_members(&self.provider, &self.signer, new).map_err(mls)?;
        let (commit, welcome) = (commit.tls_serialize_detached().map_err(mls)?, welcome.tls_serialize_detached().map_err(mls)?);
        Ok(Started { conversation: self.permitted(conversation, commit)?, welcome })
    }

    /// The group's state after this change, when its roles have to say something else then: somebody left, has a longer name, or there is a proof.
    fn roles_after(&self, conversation: &[u8], gone: &[LeafNodeIndex], new: &[KeyPackage], proof: &[u8]) -> Result<Option<Extensions<GroupContext>>, Error> {
        let group = self.conversations.get(conversation).ok_or(Error::UnknownConversation)?;
        let Some(was) = of(group.extensions()).map_err(|_| Error::Malformed("Rollen".into()))? else { return Ok(None) };
        let staying: Vec<String> = leaves(group).into_iter().filter(|l| !l.index.is_some_and(|i| gone.contains(&i))).map(|l| l.name)
            .chain(new.iter().map(|p| new_leaf(p).name)).collect();
        let mut is = Roles { admins: was.admins_among(staying.iter().map(String::as_str)), ..was.clone() };
        if !proof.is_empty() {
            is.proof = proof.to_vec();
        }
        if is == was { Ok(None) } else { with(group.extensions(), Some(&is)).map(Some) }
    }

    fn change(&mut self, conversation: &[u8], new: &[KeyPackage], gone: &[LeafNodeIndex], extensions: Extensions<GroupContext>) -> Result<Started, Error> {
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let bundle = group.commit_builder().force_self_update(true)
            .propose_removals(gone.iter().copied()).propose_adds(new.iter().cloned())
            .propose_group_context_extensions(extensions).map_err(mls)?
            .load_psks(self.provider.storage()).map_err(mls)?
            .build(self.provider.rand(), self.provider.crypto(), &self.signer, |_| true).map_err(mls)?
            .stage_commit(&self.provider).map_err(mls)?;
        let welcome = bundle.to_welcome_msg().map(|w| w.tls_serialize_detached()).transpose().map_err(mls)?.unwrap_or_default();
        let commit = bundle.commit().tls_serialize_detached().map_err(mls)?;
        Ok(Started { conversation: self.permitted(conversation, commit)?, welcome })
    }

    /// My own change, before it leaves: what the others would not take over is dropped here.
    pub(crate) fn permitted(&mut self, conversation: &[u8], commit: Vec<u8>) -> Result<Vec<u8>, Error> {
        let home = self.home.clone();
        let group = self.conversations.get_mut(conversation).ok_or(Error::UnknownConversation)?;
        let fine = group.pending_commit().is_some_and(|change| allowed(group, home.as_deref(), group.own_leaf_index(), change));
        if !fine {
            group.clear_pending_commit(self.provider.storage()).map_err(mls)?;
            return Err(Error::NotAllowed(self.identity.clone()));
        }
        Ok(commit)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Received;

    /// erika (0), max (1), max' second device (2), bernd (3)
    fn four() -> (Vec<Device>, Vec<u8>) {
        let mut all: Vec<Device> = ["erika", "max", "max", "bernd"].iter().map(|n| Device::new(n).unwrap()).collect();
        let packages: Vec<_> = all[1..].iter().map(|d| d.key_packages(1).unwrap().remove(0)).collect();
        let started = all[0].start_conversation(&packages).unwrap();
        all[1..].iter_mut().for_each(|d| { d.join(&started.welcome).unwrap(); });
        (all, started.conversation)
    }

    /// The change of [from] reaches everybody else; what each of them said to it.
    fn tell(all: &mut [Device], from: usize, cid: &[u8], commit: &[u8]) -> Vec<Result<Received, Error>> {
        all[from].accept(cid).unwrap();
        (0..all.len()).filter(|&i| i != from).map(|i| all[i].receive(commit)).collect()
    }

    fn fine(all: &mut [Device], from: usize, cid: &[u8], commit: &[u8]) {
        for (n, said) in tell(all, from, cid, commit).into_iter().enumerate() {
            assert!(matches!(said, Ok(Received::Changed { .. })), "{n}: {said:?}");
        }
        everybody_reads(all, cid);
    }

    fn everybody_reads(all: &mut [Device], cid: &[u8]) {
        for from in 0..all.len() {
            let packet = all[from].encrypt(cid, b"Hallo").unwrap();
            for to in (0..all.len()).filter(|&to| to != from) {
                assert!(matches!(all[to].receive(&packet), Ok(Received::Message { .. })), "{from} an {to}");
            }
        }
    }

    fn names(list: &[&str]) -> Vec<String> {
        list.iter().map(|n| n.to_string()).collect()
    }

    /// A changed LiChat that does not ask itself: the change as MLS makes it.
    fn forced<T>(device: &mut Device, cid: &[u8], make: impl FnOnce(&mut MlsGroup, &OpenMlsRustCrypto, &openmls_basic_credential::SignatureKeyPair) -> T) -> T {
        let Device { conversations, provider, signer, .. } = device;
        make(conversations.get_mut(cid).unwrap(), provider, signer)
    }

    fn package(device: &Device) -> KeyPackage {
        device.check_package(&device.key_packages(1).unwrap().remove(0)).unwrap().0
    }

    fn index(device: &Device, cid: &[u8], name: &str) -> LeafNodeIndex {
        leaves(&device.conversations[cid]).into_iter().find(|l| l.name == name).unwrap().index.unwrap()
    }

    #[test]
    fn who_may_what() {
        let (mut all, cid) = four();
        assert_eq!(all[1].roles(&cid).unwrap(), None);
        assert_eq!(all[3].knowing_roles(&cid).unwrap().len(), 4);
        // only somebody who is among them, and only of those who are there
        assert_eq!(all[0].set_roles(&cid, &names(&["max"]), false, false), Err(Error::NotAllowed("erika".into())));
        assert!(all[0].set_roles(&cid, &names(&["clara"]), false, false).is_err());
        assert_eq!(all[0].set_roles(&cid, &[], false, false), Err(Error::NotAllowed("erika".into())));
        let commit = all[0].set_roles(&cid, &names(&["erika"]), false, true).unwrap();
        fine(&mut all, 0, &cid, &commit);
        for device in &all {
            let roles = device.roles(&cid).unwrap().unwrap();
            assert_eq!((roles.admins, roles.everybody_adds, roles.everybody_names), (names(&["erika"]), false, true));
        }
        // the others: nothing of it, and their own state stays usable
        let clara = Device::new("clara").unwrap();
        let hers = clara.key_packages(1).unwrap();
        assert!(matches!(all[1].add_members(&cid, &hers), Err(Error::NotAllowed(_))));
        assert_eq!(all[1].remove_members(&cid, &names(&["bernd"])), Err(Error::NotAllowed("max".into())));
        assert_eq!(all[1].set_roles(&cid, &names(&["max", "erika"]), false, true), Err(Error::NotAllowed("max".into())));
        assert_eq!(all[1].end_roles(&cid), Err(Error::NotAllowed("max".into())));
        everybody_reads(&mut all, &cid);
        // new keys, a device of my own out and in: always
        let commit = all[1].update_keys(&cid).unwrap();
        fine(&mut all, 1, &cid, &commit);
        let key = all[2].identity_key();
        let commit = all[1].remove_device(&cid, &key).unwrap();
        let said = tell(&mut all, 1, &cid, &commit);
        assert!(matches!(said[1], Ok(Received::Removed { .. })) && said[0].is_ok() && said[2].is_ok());
        let fresh = all[2].key_packages(1).unwrap();
        let back = all[1].add_members(&cid, &fresh).unwrap();
        all[1].accept(&cid).unwrap();
        for i in [0, 3] { all[i].receive(&back.conversation).unwrap(); }
        all[2].join(&back.welcome).unwrap();
        everybody_reads(&mut all, &cid);
        assert_eq!(all[2].roles(&cid).unwrap().unwrap().admins, names(&["erika"]));
        // max gets it from erika, takes erika out, and so on: never none
        let commit = all[0].set_roles(&cid, &names(&["erika", "max"]), true, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        let commit = all[2].remove_members(&cid, &names(&["erika"])).unwrap();
        tell(&mut all, 2, &cid, &commit);
        all.remove(0);
        everybody_reads(&mut all, &cid);
        assert_eq!(all[2].roles(&cid).unwrap().unwrap().admins, names(&["max"]));
        assert_eq!(all[0].set_roles(&cid, &[], true, false), Err(Error::NotAllowed("max".into())));
        // everybody adds, but takes nobody out
        let started = all[2].add_members(&cid, &hers).unwrap();
        all[2].accept(&cid).unwrap();
        for i in [0, 1] { all[i].receive(&started.conversation).unwrap(); }
        all.push(clara);
        all[3].join(&started.welcome).unwrap();
        everybody_reads(&mut all, &cid);
        assert!(all[3].remove_members(&cid, &names(&["bernd"])).is_err());
        let commit = all[0].end_roles(&cid).unwrap();
        fine(&mut all, 0, &cid, &commit);
        assert_eq!(all[3].roles(&cid).unwrap(), None);
        let commit = all[3].remove_members(&cid, &names(&["bernd"])).unwrap();
        assert!(tell(&mut all, 3, &cid, &commit).iter().all(Result::is_ok));
    }

    /// What a changed LiChat sends all the same: nobody takes it over, whoever it is to throw out neither.
    #[test]
    fn nobody_follows_a_changed_app() {
        let (mut all, cid) = four();
        let commit = all[0].set_roles(&cid, &names(&["erika"]), false, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        let (erika, clara, false_erika) = (index(&all[1], &cid, "erika"), Device::new("clara").unwrap(), Device::new("erika").unwrap());
        let mut attempts: Vec<Vec<u8>> = Vec::new();
        let make = |max: &mut Device, change: &dyn Fn(&mut MlsGroup, &OpenMlsRustCrypto, &openmls_basic_credential::SignatureKeyPair) -> Vec<u8>| {
            let bytes = forced(max, &cid, |g, p, s| change(g, p, s));
            max.withdraw(&cid).unwrap();
            bytes
        };
        let with_roles = |g: &mut MlsGroup, p: &OpenMlsRustCrypto, s: &openmls_basic_credential::SignatureKeyPair, roles: Roles, gone: &[LeafNodeIndex], new: &[KeyPackage]| {
            let extensions = with(g.extensions(), Some(&roles)).unwrap();
            let bundle = g.commit_builder().force_self_update(true).propose_removals(gone.iter().copied()).propose_adds(new.iter().cloned())
                .propose_group_context_extensions(extensions).unwrap().load_psks(p.storage()).unwrap()
                .build(p.rand(), p.crypto(), s, |_| true).unwrap().stage_commit(p).unwrap();
            bundle.commit().tls_serialize_detached().unwrap()
        };
        let max = &mut all[1];
        attempts.push(make(max, &|g, p, s| g.remove_members(p, s, &[erika]).unwrap().0.tls_serialize_detached().unwrap()));
        attempts.push(make(max, &|g, p, s| g.add_members(p, s, &[package(&clara)]).unwrap().0.tls_serialize_detached().unwrap()));
        attempts.push(make(max, &|g, p, s| g.add_members(p, s, &[package(&false_erika)]).unwrap().0.tls_serialize_detached().unwrap()));
        attempts.push(make(max, &|g, p, s| g.swap_members(p, s, &[erika], &[package(&false_erika)]).unwrap().commit.tls_serialize_detached().unwrap()));
        let mine = |admins: &[&str], proof: Vec<u8>| Roles { admins: names(admins), everybody_adds: false, everybody_names: false, proof };
        attempts.push(make(max, &|g, p, s| with_roles(g, p, s, mine(&["max"], vec![]), &[], &[])));
        attempts.push(make(max, &|g, p, s| with_roles(g, p, s, mine(&["erika", "max"], vec![]), &[], &[])));
        attempts.push(make(max, &|g, p, s| with_roles(g, p, s, mine(&["max"], vec![]), &[erika], &[])));
        // with a goodbye: of somebody else, a wrong one, and one that is not needed
        let goodbye = [&[GOODBYE], &max.goodbye(&cid).unwrap()[..]].concat();
        attempts.push(make(max, &|g, p, s| with_roles(g, p, s, mine(&["max"], goodbye.clone()), &[erika], &[])));
        attempts.push(make(max, &|g, p, s| with_roles(g, p, s, mine(&["erika"], vec![GOODBYE; 97]), &[], &[])));
        attempts.push(make(max, &|g, p, s| with_roles(g, p, s, mine(&["erika"], vec![7; 9]), &[], &[])));
        // no roles any more, and rubbish in their place
        attempts.push(make(max, &|g, p, s| {
            let none = with(g.extensions(), None).unwrap();
            g.update_group_context_extensions(p, none, s).unwrap().0.tls_serialize_detached().unwrap()
        }));
        attempts.push(make(max, &|g, p, s| {
            let mut odd = g.extensions().clone();
            odd.add_or_replace(Extension::Unknown(NUMBER, UnknownExtension(vec![9]))).unwrap();
            g.update_group_context_extensions(p, odd, s).unwrap().0.tls_serialize_detached().unwrap()
        }));
        for (n, commit) in attempts.iter().enumerate() {
            for i in [0, 2, 3] {
                assert_eq!(all[i].receive(commit), Err(Error::NotAllowed("max".into())), "Versuch {n}, Gerät {i}");
            }
        }
        everybody_reads(&mut all, &cid);
    }

    /// Without roles the group's state is nobody's to change either, and roles are not smuggled in for somebody else.
    #[test]
    fn a_group_without_roles() {
        let (mut all, cid) = four();
        let commit = forced(&mut all[1], &cid, |g, p, s| {
            let extensions = with(g.extensions(), Some(&Roles { admins: names(&["bernd"]), everybody_adds: false, everybody_names: false, proof: vec![] })).unwrap();
            g.update_group_context_extensions(p, extensions, s).unwrap().0.tls_serialize_detached().unwrap()
        });
        all[1].withdraw(&cid).unwrap();
        assert_eq!(all[3].receive(&commit), Err(Error::NotAllowed("max".into())));
        let commit = forced(&mut all[1], &cid, |g, p, s| {
            let mut extensions = g.extensions().clone();
            extensions.add_or_replace(Extension::RequiredCapabilities(RequiredCapabilitiesExtension::new(&[], &[], &[]))).unwrap();
            g.update_group_context_extensions(p, extensions, s).unwrap().0.tls_serialize_detached().unwrap()
        });
        all[1].withdraw(&cid).unwrap();
        assert_eq!(all[3].receive(&commit), Err(Error::NotAllowed("max".into())));
        everybody_reads(&mut all, &cid);
    }

    /// Who leaves says so once, signed: anybody can take them out, with all their devices, and only as long as they are the ones who said it.
    #[test]
    fn leaving() {
        let (mut all, cid) = four();
        let commit = all[0].set_roles(&cid, &names(&["erika", "max"]), true, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        let goodbye = all[2].goodbye(&cid).unwrap();
        assert_eq!(all[3].goodbye_of(&cid, &goodbye).unwrap().as_deref(), Some("max"));
        let mut wrong = goodbye.clone();
        wrong[40] ^= 1;
        assert_eq!(all[3].goodbye_of(&cid, &wrong).unwrap(), None);
        let commit = all[3].take_out(&cid, &goodbye).unwrap();                  // bernd is no administrator
        let said = tell(&mut all, 3, &cid, &commit);
        assert!(said[0].is_ok() && matches!((&said[1], &said[2]), (Ok(Received::Removed { .. }), Ok(Received::Removed { .. }))));
        assert_eq!(all[0].members(&cid).unwrap(), names(&["erika", "bernd"]));
        assert_eq!(all[0].roles(&cid).unwrap().unwrap().admins, names(&["erika"]));
        // back again, no administrator any more; the old goodbye says nothing now
        let fresh: Vec<_> = [1, 2].iter().map(|&i: &usize| all[i].key_packages(1).unwrap().remove(0)).collect();
        let back = all[3].add_members(&cid, &fresh).unwrap();
        all[3].accept(&cid).unwrap();
        all[0].receive(&back.conversation).unwrap();
        for i in [1, 2] { all[i].join(&back.welcome).unwrap(); }
        everybody_reads(&mut all, &cid);
        assert_eq!(all[3].goodbye_of(&cid, &goodbye).unwrap(), None);
        assert!(all[3].take_out(&cid, &goodbye).is_err());
        assert_eq!(all[1].roles(&cid).unwrap().unwrap().admins, names(&["erika"]));
        // the last administrator hands over first
        let goodbye = all[0].goodbye(&cid).unwrap();
        assert_eq!(all[3].take_out(&cid, &goodbye), Err(Error::NotAllowed("bernd".into())));
        let commit = all[0].set_roles(&cid, &names(&["erika", "bernd"]), true, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        let goodbye = all[0].goodbye(&cid).unwrap();                            // her leaf is a new one since
        let commit = all[1].take_out(&cid, &goodbye).unwrap();
        tell(&mut all, 1, &cid, &commit);
        all.remove(0);
        everybody_reads(&mut all, &cid);
        assert_eq!(all[0].roles(&cid).unwrap().unwrap().admins, names(&["bernd"]));
    }

    /// An administrator's device out of a backup: anybody lets it in, but only the one the old key named.
    #[test]
    fn an_administrator_comes_back() {
        let (mut all, cid) = four();
        let commit = all[0].set_roles(&cid, &names(&["erika"]), false, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        let (old, mut new, other) = (all[0].bare().unwrap(), Device::new("erika").unwrap(), Device::new("erika").unwrap());
        let packet = old.hand_over(&new, 1_798_000_000).unwrap();
        let said = sicherung::check_return(&packet).unwrap();
        assert!(all[3].replace_device(&cid, &said.old, &said.packages[0], &[]).is_err(), "without the proof");
        assert!(all[3].replace_device(&cid, &said.old, &other.last_resort_key_package().unwrap(), &packet).is_err(), "another device");
        let started = all[3].replace_device(&cid, &said.old, &said.packages[0], &packet).unwrap();
        all[3].accept(&cid).unwrap();
        for i in [1, 2] { all[i].receive(&started.conversation).unwrap(); }
        new.join(&started.welcome).unwrap();
        all[0] = new;
        everybody_reads(&mut all, &cid);
        let commit = all[0].set_roles(&cid, &names(&["erika", "max"]), false, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        // a device of theirs that reads nothing any more, the same key: as before
        let (key, fresh) = (all[0].identity_key(), all[0].key_packages(1).unwrap());
        let again = all[3].take_in_again(&cid, &[key], &fresh).unwrap();
        all[3].accept(&cid).unwrap();
        for i in [1, 2] { all[i].receive(&again.conversation).unwrap(); }
        all[0].join(&again.welcome).unwrap();
        everybody_reads(&mut all, &cid);
    }

    /// Addresses come behind the names: the same people keep the office, and a short name in the list never gets a second owner.
    #[test]
    fn roles_and_addresses() {
        let (mut all, cid) = four();
        let commit = all[0].set_roles(&cid, &names(&["erika", "max"]), true, true).unwrap();
        fine(&mut all, 0, &cid, &commit);
        all.iter_mut().for_each(|d| d.set_home("a.example").unwrap());
        for at in 0..4 {
            let commit = all[at].take_address(&cid).unwrap();
            fine(&mut all, at, &cid, &commit);
            assert_eq!(all[3].roles(&cid).unwrap().unwrap().admins, names(&["erika", "max"]));
        }
        assert_eq!(of(all[3].conversations[&cid].extensions()).unwrap().unwrap().admins, names(&["erika", "max"]), "still short in the group");
        let mut other = Device::new("erika").unwrap();
        other.set_home("b.example").unwrap();
        let theirs = vec![("erika@b.example".to_string(), other.key_packages_for_others(1).unwrap().remove(0))];
        let started = all[3].add_others(&cid, &theirs).unwrap();                    // writes the whole names with it
        all[3].accept(&cid).unwrap();
        for i in 0..3 { all[i].receive(&started.conversation).unwrap(); }
        other.join(&started.welcome).unwrap();
        assert_eq!(all[0].roles(&cid).unwrap().unwrap().admins, names(&["erika", "max"]));
        assert_eq!(other.roles(&cid).unwrap().unwrap().admins, names(&["erika@a.example", "max@a.example"]));
        assert!(other.remove_members(&cid, &names(&["max@a.example"])).is_err(), "the other erika is none");
        all.push(other);
        everybody_reads(&mut all, &cid);
        let again = Device::load(&all[0].save(&[7; 32]).unwrap(), &[7; 32]).unwrap();
        assert_eq!(again.roles(&cid).unwrap(), all[0].roles(&cid).unwrap());
    }

    /// An app from before: no roles while it is there, and it does not come in later; its device says it after the update.
    #[test]
    fn an_older_app() {
        let (mut all, cid) = four();
        let mut old = Device::new("clara").unwrap();
        let plain = KeyPackage::builder().leaf_node_capabilities(Capabilities::new(None, None, None, None, None))
            .build(crate::CIPHERSUITE, &old.provider, &old.signer, old.credential.clone()).unwrap();
        let bytes = openmls::prelude::MlsMessageOut::from(plain.key_package().clone());
        let bytes = [plain.key_package().tls_serialize_detached().unwrap(), bytes.tls_serialize_detached().unwrap()]
            .into_iter().find(|b| Device::key_package_owner(b).is_ok()).unwrap();
        assert!(!all[0].key_package_knows_roles(&bytes).unwrap());
        assert!(all[0].key_package_knows_roles(&all[1].key_packages(1).unwrap()[0]).unwrap());
        let started = all[0].add_members(&cid, &[bytes.clone()]).unwrap();
        all[0].accept(&cid).unwrap();
        for i in 1..4 { all[i].receive(&started.conversation).unwrap(); }
        old.join(&started.welcome).unwrap();
        all.push(old);
        everybody_reads(&mut all, &cid);
        assert_eq!(all[1].knowing_roles(&cid).unwrap().len(), 4);
        assert!(all[0].set_roles(&cid, &names(&["erika"]), false, false).is_err());
        everybody_reads(&mut all, &cid);
        let commit = all[4].renew_leaf(&cid).unwrap();
        fine(&mut all, 4, &cid, &commit);
        assert_eq!(all[1].knowing_roles(&cid).unwrap().len(), 5);
        let commit = all[0].set_roles(&cid, &names(&["erika"]), false, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        let mut second = Device::new("doris").unwrap();
        let plain = KeyPackage::builder().leaf_node_capabilities(Capabilities::new(None, None, None, None, None))
            .build(crate::CIPHERSUITE, &second.provider, &second.signer, second.credential.clone()).unwrap();
        assert!(all[0].add_members(&cid, &[plain.key_package().tls_serialize_detached().unwrap()]).is_err());
        assert!(second.renew_leaf(&cid).is_err());
        everybody_reads(&mut all, &cid);
    }

    #[test]
    fn asking_over_a_link() {
        let (max, key, value) = (Device::new("max").unwrap(), [1; 32], [2; 16]);
        let request = max.join_request(&key, &value, "max@a.example").unwrap();
        assert_eq!(join_request_by(&request, &key, &value, "max@a.example").unwrap(), max.identity_key());
        assert!(join_request_by(&request, &key, &value, "erika@a.example").is_err());
        assert!(join_request_by(&request, &[3; 32], &value, "max@a.example").is_err());
        assert!(join_request_by(&request, &key, &[3; 16], "max@a.example").is_err());
        assert!(join_request_by(&request[1..], &key, &value, "max@a.example").is_err());
        // moved from one field into the next
        assert!(join_request_by(&request, &[1; 31], &[&[1], &value[..]].concat(), "max@a.example").is_err());
    }

    #[test]
    fn rubbish() {
        let good = Roles { admins: names(&["erika", "max@b.example"]), everybody_adds: true, everybody_names: false, proof: vec![1, 2] };
        let bytes = good.write().unwrap();
        assert_eq!(Roles::read(&bytes), Some(good));
        for cut in 0..bytes.len() - 2 {
            assert_eq!(Roles::read(&bytes[..cut]), None, "{cut}");
        }
        assert_eq!(Roles::read(&[2, 0, 0]), None);
        assert_eq!(Roles::read(&[1, 4, 0]), None);
        assert_eq!(Roles::read(&[1, 0, 1, 0, 1, 0xff]), None);
    }

    /// max (1) makes a change of his own to a group where only erika decides, and takes bernd (3) in again with it.
    fn again(everybody_adds: bool, admins: &[&str], out: &[&str], by_max: impl Fn(&mut Vec<KeyPackage>)) -> (Vec<Device>, Vec<u8>, Result<Vec<u8>, Error>) {
        let (mut all, cid) = four();
        let commit = all[0].set_roles(&cid, &names(&["erika"]), everybody_adds, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        let mut new = vec![package(&all[3])];
        by_max(&mut new);
        let gone: Vec<_> = out.iter().chain(&["bernd"]).map(|n| index(&all[1], &cid, n)).collect();
        let roles = Roles { admins: names(admins), everybody_adds, everybody_names: false, proof: Vec::new() };
        let (_, welcome) = forced(&mut all[1], &cid, |g, p, s| {
            let ext = with(g.extensions(), Some(&roles)).unwrap();
            let bundle = g.commit_builder().force_self_update(true).propose_removals(gone.clone()).propose_adds(new.clone())
                .propose_group_context_extensions(ext).unwrap().load_psks(p.storage()).unwrap()
                .build(p.rand(), p.crypto(), s, |_| true).unwrap().stage_commit(p).unwrap();
            (bundle.commit().tls_serialize_detached().unwrap(), bundle.to_welcome_msg().unwrap().tls_serialize_detached().unwrap())
        });
        let said = all[3].join(&welcome);
        (all, cid, said)
    }

    #[test]
    fn taken_in_again_only_as_the_rules_were() {
        let stranger = |new: &mut Vec<KeyPackage>| new.push(package(&Device::new("mallory").unwrap()));
        let second = |new: &mut Vec<KeyPackage>| new.push(package(&Device::new("erika").unwrap()));
        let own = |new: &mut Vec<KeyPackage>| new.push(package(&Device::new("max").unwrap()));
        let nobody = |_: &mut Vec<KeyPackage>| {};
        for (n, (all, cid, said)) in [again(false, &["max"], &["erika"], stranger), again(false, &["max"], &[], nobody), again(false, &["erika", "max"], &[], nobody),
            again(false, &["erika"], &[], stranger), again(true, &["erika"], &[], second), again(true, &["max"], &["erika"], nobody)].into_iter().enumerate()
        {
            assert!(matches!(&said, Err(Error::NotAllowed(who)) if who == "max"), "{n}: {said:?}");
            assert_eq!(all[3].not_followed(), cid);
            // … and the old state is still there, whole
            assert_eq!((all[3].roles(&cid).unwrap().unwrap().admins, all[3].identities(&cid).unwrap().len()), (names(&["erika"]), 4), "{n}");
        }
        for (n, (_, _, said)) in [again(false, &["erika"], &[], nobody), again(false, &["erika"], &[], own), again(true, &["erika"], &[], stranger)].into_iter().enumerate() {
            assert!(said.is_ok(), "{n}: {said:?}");
        }
    }

    /// erika changed the group while bernd's device had lost it: she takes it in again, whatever it says now. max does it only then in vain.
    #[test]
    fn an_administrator_takes_in_again_after_any_change() {
        for (by, fine_with) in [(0, true), (1, false)] {
            let (mut all, cid) = four();
            let commit = all[0].set_roles(&cid, &names(&["erika"]), false, false).unwrap();
            fine(&mut all, 0, &cid, &commit);
            let commit = all[0].set_roles(&cid, &names(&["erika", "max"]), true, true).unwrap();
            all[0].accept(&cid).unwrap();
            for i in [1, 2] { all[i].receive(&commit).unwrap(); }          // not bernd
            let key = all[3].identity_key();
            let fresh = all[3].key_packages(1).unwrap();
            let again = all[by].take_in_again(&cid, &[key], &fresh).unwrap();
            assert_eq!(all[3].join(&again.welcome).is_ok(), fine_with, "{by}");
            if fine_with {
                assert_eq!(all[3].roles(&cid).unwrap().unwrap().admins, names(&["erika", "max"]));
            }
        }
    }

    /// Put out by the rules and invited later by somebody who may by now: an invitation, not a repair.
    #[test]
    fn invited_after_having_been_put_out() {
        let (mut all, cid) = four();
        let commit = all[0].set_roles(&cid, &names(&["erika"]), false, false).unwrap();
        fine(&mut all, 0, &cid, &commit);
        let commit = all[0].remove_members(&cid, &names(&["bernd"])).unwrap();
        all[0].accept(&cid).unwrap();
        for d in &mut all[1..] { d.receive(&commit).unwrap(); }
        let commit = all[0].set_roles(&cid, &names(&["erika", "max"]), false, false).unwrap();
        all[0].accept(&cid).unwrap();
        for i in [1, 2] { all[i].receive(&commit).unwrap(); }
        let fresh = all[3].key_packages(1).unwrap();
        let again = all[1].add_members(&cid, &fresh).unwrap();
        assert!(all[3].join(&again.welcome).is_ok());
    }

    /// The first welcome already: roles nobody has, or a person who is not there.
    #[test]
    fn let_in_only_with_whole_roles() {
        for admins in [names(&[]), names(&["paul"]), names(&["erika", "erika"])] {
            let (mut all, cid) = four();
            let new = Device::new("lena").unwrap();
            let (packed, mut lena) = (package(&new), new);
            let roles = Roles { admins: admins.clone(), everybody_adds: false, everybody_names: false, proof: Vec::new() };
            let (_, welcome) = forced(&mut all[0], &cid, |g, p, s| {
                let ext = with(g.extensions(), Some(&roles)).unwrap();
                let bundle = g.commit_builder().force_self_update(true).propose_adds(vec![packed.clone()])
                    .propose_group_context_extensions(ext).unwrap().load_psks(p.storage()).unwrap()
                    .build(p.rand(), p.crypto(), s, |_| true).unwrap().stage_commit(p).unwrap();
                (bundle.commit().tls_serialize_detached().unwrap(), bundle.to_welcome_msg().unwrap().tls_serialize_detached().unwrap())
            });
            assert!(lena.join(&welcome).is_err(), "{admins:?}");
        }
    }
}
