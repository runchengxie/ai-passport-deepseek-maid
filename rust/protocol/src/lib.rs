#![no_std]
#![forbid(unsafe_code)]
//! APU1 framing with the UL2 link envelope used by AI Passport USB firmware.
use core::str;

pub const MAX: usize = 4088;
pub const WIRE: usize = MAX + 20;
const MAGIC: &[u8] = b"\0APU1";

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub struct Packet<'a> {
    pub link: u32,
    pub binary: bool,
    pub data: &'a [u8],
}

fn crc(data: &[u8]) -> [u8; 4] {
    let mut c = !0u32;
    for &b in data {
        c ^= b as u32;
        for _ in 0..8 {
            c = (c >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(c & 1));
        }
    }
    (!c).to_le_bytes()
}

impl<'a> Packet<'a> {
    fn valid(self) -> bool {
        self.link != 0
            && self.data.len() <= MAX
            && (self.binary || str::from_utf8(self.data).is_ok())
    }
    pub fn encode(self, out: &mut [u8]) -> Option<usize> {
        if !self.valid() || out.len() < self.data.len() + 20 {
            return None;
        }
        let end = 16 + self.data.len();
        out[..6].copy_from_slice(b"\0APU1\x02");
        out[6..8].copy_from_slice(&((self.data.len() + 8) as u16).to_le_bytes());
        out[8..11].copy_from_slice(b"UL2");
        out[11] = if self.binary { 2 } else { 1 };
        out[12..16].copy_from_slice(&self.link.to_le_bytes());
        out[16..end].copy_from_slice(self.data);
        let sum = crc(&out[5..end]);
        out[end..end + 4].copy_from_slice(&sum);
        Some(end + 4)
    }
    pub fn envelope(body: &'a [u8]) -> Option<Self> {
        let header = body.get(..8)?;
        if !header.starts_with(b"UL2") || !matches!(header[3], 1 | 2) {
            return None;
        }
        let p = Self {
            link: u32::from_le_bytes(header[4..].try_into().ok()?),
            binary: header[3] == 2,
            data: &body[8..],
        };
        p.valid().then_some(p)
    }
}

/// Caller supplies monotonic milliseconds. Noise and partial frames never grow storage.
pub struct Decoder {
    buf: [u8; WIRE],
    used: usize,
    start: u64,
    last: u64,
}
impl Default for Decoder {
    fn default() -> Self {
        Self {
            buf: [0; WIRE],
            used: 0,
            start: 0,
            last: 0,
        }
    }
}
impl Decoder {
    pub fn expire(&mut self, now: u64) {
        if now < self.last || now.saturating_sub(self.start) >= 6000 {
            self.used = 0;
        }
        self.last = now;
    }
    fn discard(&mut self, n: usize) {
        self.buf.copy_within(n..self.used, 0);
        self.used -= n;
        self.start = self.last;
    }
    pub fn feed(&mut self, bytes: &[u8], now: u64, mut receive: impl FnMut(Packet<'_>)) {
        self.expire(now);
        for &byte in bytes {
            if self.used == 0 {
                self.start = now;
            }
            self.buf[self.used] = byte;
            self.used += 1;
            while self.used > 0 {
                let n = self.used.min(5);
                if self.buf[..n] != MAGIC[..n] {
                    self.discard(1);
                    continue;
                }
                if self.used < 8 {
                    break;
                }
                let size = u16::from_le_bytes([self.buf[6], self.buf[7]]) as usize;
                if !matches!(self.buf[5], 1 | 2) || size > MAX + 8 {
                    self.discard(1);
                    continue;
                }
                let end = 8 + size;
                if self.used < end + 4 {
                    break;
                }
                if crc(&self.buf[5..end]) != self.buf[end..end + 4] {
                    self.discard(1);
                    continue;
                }
                if self.buf[5] == 2 {
                    if let Some(p) = Packet::envelope(&self.buf[8..end]) {
                        receive(p);
                    }
                }
                self.discard(end + 4);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bounds_and_kinds() {
        let mut out = [0; WIRE];
        let max = Packet {
            link: 42,
            binary: true,
            data: &[255; MAX],
        };
        assert_eq!(max.encode(&mut out), Some(WIRE));
        assert_eq!(Packet::envelope(&out[8..WIRE - 4]), Some(max));
        assert!(max.encode(&mut out[..WIRE - 1]).is_none());
        for p in [
            Packet { link: 0, ..max },
            Packet {
                binary: false,
                ..max
            },
            Packet {
                data: &[0; MAX + 1],
                ..max
            },
        ] {
            assert!(p.encode(&mut out).is_none());
        }
        for body in [
            b"UL2".as_slice(),
            b"UL2\x01\0\0\0\0",
            b"UL2\x03\x01\0\0\0",
            b"UL2\x01\x01\0\0\0\xff",
        ] {
            assert!(Packet::envelope(body).is_none());
        }
    }
    #[test]
    fn fragmented_noise_and_corruption() {
        let mut decoder = Decoder::default();
        let mut wire = [0; WIRE];
        for data in ["中文".as_bytes(), &[], &[1; MAX]] {
            let p = Packet {
                link: u32::MAX,
                binary: false,
                data,
            };
            let n = p.encode(&mut wire).unwrap();
            let mut seen = 0;
            decoder.feed(b"noise\0APU1\x02\xff\xff", 1, |_| panic!());
            wire[n - 1] ^= 1;
            decoder.feed(&wire[..n], 1, |_| panic!());
            wire[n - 1] ^= 1;
            for piece in wire[..n].chunks(3) {
                decoder.feed(piece, 2, |got| {
                    assert_eq!(got, p);
                    seen += 1;
                });
            }
            assert_eq!(seen, 1);
        }
    }
    #[test]
    fn total_deadline_and_clock_rollback() {
        let mut decoder = Decoder::default();
        for end in [6010, 5] {
            decoder.feed(b"\0APU1\x02\0\x10", 10, |_| panic!());
            decoder.feed(b"late", 6009, |_| panic!());
            assert_eq!(decoder.used, 12);
            decoder.expire(end);
            assert_eq!(decoder.used, 0);
        }
    }
}
