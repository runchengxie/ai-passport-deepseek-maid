#![no_std]
#![forbid(unsafe_code)]
//! Compile-only alternative to the ESP-IDF worker. Single executor, no ISR access.
pub mod desk;
use embassy_sync::{blocking_mutex::raw::NoopRawMutex, channel::Channel};
use passport_protocol::{Decoder, Packet};

pub struct Opus {
    len: u16,
    bytes: [u8; 1275],
}
impl Opus {
    pub fn payload(&self) -> &[u8] {
        &self.bytes[..self.len as usize]
    }
}
#[derive(Default, Debug, PartialEq)]
pub struct Counts {
    pub accepted: u32,
    pub rejected: u32,
    pub full: u32,
}

pub struct AudioRx {
    decoder: Decoder,
    queue: Channel<NoopRawMutex, Opus, 4>,
    active: Option<(u32, u32)>,
}
// Includes four Opus slots and the decoder. Excludes the async future and stack.
const _: () = assert!(core::mem::size_of::<AudioRx>() <= 10 * 1024);

impl Default for AudioRx {
    fn default() -> Self {
        Self {
            decoder: Decoder::default(),
            queue: Channel::new(),
            active: None,
        }
    }
}

impl AudioRx {
    /// Clear both the partial frame and queued audio on cancellation or turn change.
    pub fn select(&mut self, link: u32, turn: u32) {
        self.queue.clear();
        self.decoder = Decoder::default();
        self.active = (link != 0 && turn != 0).then_some((link, turn));
    }
    pub fn pop(&self) -> Option<Opus> {
        self.queue.try_receive().ok()
    }
    pub fn feed(&mut self, bytes: &[u8], now_ms: u64) -> Counts {
        let mut counts = Counts::default();
        self.decoder
            .feed(bytes, now_ms, |Packet { link, binary, data }| {
                if !binary
                    || !(9..=1283).contains(&data.len())
                    || !data.starts_with(b"PAT1")
                    || self.active
                        != Some((link, u32::from_be_bytes(data[4..8].try_into().unwrap())))
                {
                    counts.rejected += 1;
                    return;
                }
                let mut frame = Opus {
                    len: (data.len() - 8) as u16,
                    bytes: [0; 1275],
                };
                frame.bytes[..data.len() - 8].copy_from_slice(&data[8..]);
                if self.queue.try_send(frame).is_ok() {
                    counts.accepted += 1;
                } else {
                    counts.full += 1;
                }
            });
        counts
    }
    #[cfg(target_os = "none")]
    pub async fn read_once(
        &mut self,
        rx: &mut esp_hal::usb::usb_serial_jtag::UsbSerialJtagRx<'_, esp_hal::Async>,
        clock: impl FnOnce() -> u64,
    ) -> Result<Counts, esp_hal::usb::usb_serial_jtag::RxError> {
        let mut buf = [0; 256];
        let n = rx.read_async(&mut buf).await?;
        Ok(self.feed(&buf[..n], clock()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bounded_fifo_and_cancel() {
        let mut rx = AudioRx::default();
        let mut wire = [0; 32];
        rx.select(3, 7);
        let mut data = *b"PAT1\0\0\0\x07a";
        for i in 0..5 {
            data[8] = i;
            let n = Packet {
                link: 3,
                binary: true,
                data: &data,
            }
            .encode(&mut wire)
            .unwrap();
            let result = rx.feed(&wire[..n], i as u64);
            assert_eq!(result.full, u32::from(i == 4));
        }
        assert_eq!(rx.pop().unwrap().payload(), &[0]);
        assert_eq!(rx.pop().unwrap().payload(), &[1]);
        rx.feed(&wire[..6], 5);
        rx.select(3, 8);
        assert!(rx.pop().is_none());
        assert_eq!(rx.feed(&wire[6..29], 6), Counts::default());
        assert_eq!(rx.feed(&wire[..29], 7).rejected, 1);
        rx.select(0, 0);
        assert_eq!(rx.feed(&wire[..29], 8).rejected, 1);
    }
}
