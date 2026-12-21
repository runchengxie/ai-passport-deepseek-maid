//! Offline four-card state machine. Decisions are local simulation results only.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum State {
    Running,
    Waiting,
    Done,
    Failed,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Key {
    pub epoch: u32,
    pub slot: u8,
    pub revision: u32,
}

#[derive(Clone, Copy)]
struct Card {
    revision: u32,
    state: State,
    decision: Option<bool>,
}

#[derive(Default)]
pub struct Desk {
    epoch: u32,
    cards: [Option<Card>; 4],
    visible: Option<Key>,
}

impl Desk {
    pub fn connect(&mut self, epoch: u32) {
        if epoch > self.epoch {
            self.epoch = epoch;
            self.cards = [None; 4];
            self.visible = None;
        }
    }

    pub fn update(&mut self, key: Key, state: State) -> bool {
        if key.epoch == 0 || key.epoch != self.epoch || key.revision == 0 {
            return false;
        }
        let Some(card) = self.cards.get_mut(key.slot as usize) else {
            return false;
        };
        if card.is_some_and(|old| old.revision >= key.revision) {
            return false;
        }
        if self.visible.is_some_and(|k| k.slot == key.slot) {
            self.visible = None;
        }
        *card = Some(Card {
            revision: key.revision,
            state,
            decision: None,
        });
        true
    }

    // Hide the card on sleep, menu entry or voice capture. A held key cannot
    // approve a replacement revision until it has been displayed again.
    pub fn hide(&mut self) {
        self.visible = None;
    }
    pub fn show(&mut self, slot: u8) -> Option<(Key, State, Option<bool>)> {
        self.hide();
        let card = (*self.cards.get(slot as usize)?)?;
        let key = Key {
            epoch: self.epoch,
            slot,
            revision: card.revision,
        };
        self.visible = Some(key);
        Some((key, card.state, card.decision))
    }

    pub fn simulate(&mut self, key: Key, approve: bool) -> bool {
        if self.visible != Some(key) {
            return false;
        }
        let Some(Some(card)) = self.cards.get_mut(key.slot as usize) else {
            return false;
        };
        if card.state != State::Waiting || card.decision.is_some() {
            return false;
        }
        card.decision = Some(approve);
        self.hide();
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn stale_and_hidden_decisions_do_not_apply() {
        let mut desk = Desk::default();
        desk.connect(1);
        let key = Key {
            epoch: 1,
            slot: 0,
            revision: 1,
        };
        assert!(desk.update(key, State::Waiting));
        assert!(!desk.simulate(key, true));
        desk.show(0);
        desk.hide();
        assert!(!desk.simulate(key, true));
        desk.show(0);
        let next = Key { revision: 2, ..key };
        assert!(desk.update(next, State::Waiting));
        assert!(!desk.simulate(key, true));
        assert!(!desk.simulate(next, true));
        desk.show(0);
        assert!(desk.simulate(next, false));
        assert_eq!(desk.show(0).unwrap().2, Some(false));
        assert!(!desk.simulate(next, true));
        assert!(!desk.update(key, State::Waiting));
        let other = Key { slot: 3, ..key };
        assert!(desk.update(other, State::Running));
        desk.show(3);
        assert!(!desk.simulate(other, true));
        desk.connect(2);
        assert!(desk.show(0).is_none());
        assert!(!desk.update(other, State::Waiting));
        assert!(!desk.update(
            Key {
                slot: 4,
                epoch: 2,
                ..key
            },
            State::Running
        ));
    }
}

#[cfg(test)]
mod focus_tests {
    use super::*;
    #[test]
    fn switching_focus_invalidates_a_button_release() {
        let mut desk = Desk::default();
        desk.connect(4);
        let a = Key {
            epoch: 4,
            slot: 0,
            revision: 1,
        };
        let b = Key { slot: 2, ..a };
        for key in [a, b] {
            assert!(desk.update(key, State::Waiting));
        }
        desk.show(0);
        desk.show(2);
        assert!(!desk.simulate(a, true));
        assert!(desk.simulate(b, true));
        assert_eq!(desk.show(2).unwrap().2, Some(true));
        assert_eq!(desk.show(0).unwrap().2, None);
    }
}
