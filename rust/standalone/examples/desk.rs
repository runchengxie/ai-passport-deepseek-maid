//! Synthetic local controls only. No agent connections or outbound commands.
use passport_queue_probe::desk::{Desk, Key, State};
use std::io::{self, BufRead};

fn main() -> io::Result<()> {
    let mut desk = Desk::default();
    let mut epoch = 1;
    let mut revision = 1;
    let mut selected = 0;
    let mut connected = false;
    println!(
        "Offline demo. Enter 1-4 to view, y/n to simulate, r to revise, c to reconnect, q to quit."
    );
    let mut input = io::stdin().lock().lines();
    loop {
        if !connected {
            connected = true;
            desk.connect(epoch);
            let states = [State::Waiting, State::Running, State::Done, State::Failed];
            for (slot, state) in states.into_iter().enumerate() {
                desk.update(
                    Key {
                        epoch,
                        slot: slot as u8,
                        revision: 1,
                    },
                    state,
                );
            }
        }
        for slot in 0..4 {
            let (key, state, decision) = desk.show(slot).unwrap();
            let source = if slot < 2 { "Codex" } else { "Hermes" };
            let marker = if slot == selected { ">" } else { " " };
            let simulated = match decision {
                Some(true) => " [simulated yes]",
                Some(false) => " [simulated no]",
                None => "",
            };
            println!(
                "{marker} {} {source} #{} v{} {state:?}{simulated}",
                slot + 1,
                slot % 2 + 1,
                key.revision
            );
        }
        let key = desk.show(selected).unwrap().0;
        let Some(line) = input.next() else {
            break;
        };
        match line?.trim() {
            s @ ("1" | "2" | "3" | "4") => selected = s.as_bytes()[0] - b'1',
            answer @ ("y" | "n") => {
                if !desk.simulate(key, answer == "y") {
                    println!("No pending decision.");
                }
            }
            "r" => {
                revision += 1;
                desk.update(Key { revision, ..key }, State::Waiting);
            }
            "c" => {
                epoch += 1;
                revision = 1;
                connected = false;
            }
            "q" => break,
            _ => println!("Unknown input."),
        }
    }
    Ok(())
}
