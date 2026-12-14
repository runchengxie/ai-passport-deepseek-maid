#![cfg_attr(target_os = "none", no_std)]
//! Synchronous C boundary. Neither function retains caller pointers.
use core::slice;
use passport_protocol::{Packet, MAX, WIRE};

#[cfg(target_os = "none")]
#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    extern "C" {
        fn abort() -> !;
    }
    // ESP-IDF supplies abort and its configured panic handling.
    unsafe { abort() }
}

/// # Safety
/// Input must be readable for len bytes. Output must be writable for cap
/// bytes and disjoint from input for the duration of this call.
#[no_mangle]
pub unsafe extern "C" fn passport_encode(
    link: u32,
    binary: bool,
    input: *const u8,
    len: usize,
    out: *mut u8,
    cap: usize,
) -> usize {
    if len > MAX || cap > WIRE || out.is_null() || (len != 0 && input.is_null()) {
        return 0;
    }
    let data = if len == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(input, len) }
    };
    Packet { link, binary, data }
        .encode(unsafe { slice::from_raw_parts_mut(out, cap) })
        .unwrap_or(0)
}

/// # Safety
/// Input must be readable for len bytes. Returns 0 on rejection, 1 for text, 2 for binary.
#[no_mangle]
pub unsafe extern "C" fn passport_kind(link: u32, input: *const u8, len: usize) -> u8 {
    if len > MAX + 8 || input.is_null() {
        return 0;
    }
    Packet::envelope(unsafe { slice::from_raw_parts(input, len) })
        .filter(|p| p.link == link)
        .map_or(0, |p| if p.binary { 2 } else { 1 })
}
