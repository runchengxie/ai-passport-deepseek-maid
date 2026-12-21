//! Bench-only POSIX UL2 bridge. Connect only to the local replay server.
use futures_util::{SinkExt, StreamExt};
use nix::{
    libc,
    sys::termios::{self, SetArg, Termios},
};
use passport_protocol::{Decoder, Packet, MAX, WIRE};
use std::{
    env,
    fs::{File, OpenOptions},
    io::{self, Read, Write},
    os::unix::{fs::OpenOptionsExt, io::AsRawFd},
    time::{Duration, Instant},
};
use tokio::{
    io::unix::AsyncFd,
    signal::unix::{signal, SignalKind},
    time::timeout,
};
use tokio_tungstenite::{
    connect_async_with_config,
    tungstenite::{client::IntoClientRequest, protocol::WebSocketConfig, Message},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const LIMIT: Duration = Duration::from_secs(5);

struct Port {
    file: File,
    original: Termios,
}
impl Port {
    fn open(path: &str) -> Result<Self> {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .custom_flags(libc::O_NONBLOCK | libc::O_NOCTTY)
            .open(path)?;
        let original = termios::tcgetattr(&file)?;
        // SAFETY: the live tty descriptor is owned here. TIOCEXCL takes no pointer.
        if unsafe { libc::ioctl(file.as_raw_fd(), libc::TIOCEXCL) } < 0 {
            return Err(io::Error::last_os_error().into());
        }
        let port = Self { file, original };
        let mut raw = port.original.clone();
        termios::cfmakeraw(&mut raw);
        termios::tcsetattr(&port.file, SetArg::TCSANOW, &raw)?;
        Ok(port)
    }
}
impl AsRawFd for Port {
    fn as_raw_fd(&self) -> i32 {
        self.file.as_raw_fd()
    }
}
impl Drop for Port {
    fn drop(&mut self) {
        let _ = termios::tcsetattr(&self.file, SetArg::TCSANOW, &self.original);
        // SAFETY: release the exclusive mode before closing our own descriptor.
        unsafe {
            libc::ioctl(self.as_raw_fd(), libc::TIOCNXCL);
        }
    }
}
async fn write_frame(port: &AsyncFd<Port>, mut data: &[u8]) -> Result<()> {
    while !data.is_empty() {
        let n = port
            .async_io(tokio::io::Interest::WRITABLE, |p| (&p.file).write(data))
            .await?;
        if n == 0 {
            return Err("short write".into());
        }
        data = &data[n..];
    }
    Ok(())
}

type Socket =
    tokio_tungstenite::WebSocketStream<tokio_tungstenite::MaybeTlsStream<tokio::net::TcpStream>>;
#[derive(Default)]
struct Session {
    decoder: Decoder,
    ws: Option<Socket>,
    link: u32,
}
impl Session {
    async fn close(&mut self) {
        if let Some(mut socket) = self.ws.take() {
            let _ = timeout(Duration::from_secs(1), socket.close(None)).await;
        }
    }

    async fn upload(&mut self, input: &[u8], now: u64, number: u16, token: &str) -> Result<()> {
        // No cross-read backlog. At most one full decoder plus one serial read.
        let mut batch = Vec::new();
        self.decoder.feed(input, now, |p| {
            batch.push((
                p.link,
                if p.binary {
                    Message::binary(p.data.to_vec())
                } else {
                    Message::text(String::from_utf8_lossy(p.data).into_owned())
                },
            ));
        });
        for (id, msg) in batch {
            let hello = match &msg {
                Message::Text(t) => serde_json::from_str::<serde_json::Value>(t)
                    .is_ok_and(|v| v.get("type").and_then(|s| s.as_str()) == Some("hello")),
                _ => false,
            };
            if hello {
                self.close().await;
                let mut request =
                    format!("ws://127.0.0.1:{number}/xiaozhi/v1/").into_client_request()?;
                request
                    .headers_mut()
                    .insert("Authorization", format!("Bearer {token}").parse()?);
                let cfg = WebSocketConfig::default()
                    .max_message_size(Some(MAX))
                    .max_frame_size(Some(MAX))
                    .read_buffer_size(8192)
                    .write_buffer_size(0)
                    .max_write_buffer_size(16384);
                let (socket, _) =
                    timeout(LIMIT, connect_async_with_config(request, Some(cfg), true)).await??;
                self.link = id;
                self.ws = Some(socket);
            }
            if id == self.link {
                if let Some(socket) = self.ws.as_mut() {
                    timeout(LIMIT, socket.send(msg)).await??;
                }
            }
        }

        Ok(())
    }
    async fn download(
        &mut self,
        msg: Message,
        port: &AsyncFd<Port>,
        wire: &mut [u8],
    ) -> Result<()> {
        match msg {
            Message::Text(_) | Message::Binary(_) => {
                let n = Packet {
                    link: self.link,
                    binary: msg.is_binary(),
                    data: msg.into_data().as_ref(),
                }
                .encode(wire)
                .ok_or("invalid message")?;
                timeout(LIMIT, write_frame(port, &wire[..n])).await??;
            }

            Message::Ping(_) => timeout(LIMIT, self.ws.as_mut().unwrap().flush()).await??,
            _ => {}
        }
        Ok(())
    }
}

async fn run(session: &mut Session, path: &str, number: u16, token: &str) -> Result<()> {
    let tty = Port::open(path)?;
    // SAFETY: Port owns one File and never closes or replaces its fd while registered.
    let port = unsafe { AsyncFd::register(tty) }.map_err(io::Error::from)?;
    let mut input = [0; 256];
    let mut wire = [0; WIRE];
    let origin = Instant::now();
    let mut idle = tokio::time::interval(Duration::from_millis(200));
    loop {
        tokio::select! {
            _ = idle.tick() => session.decoder.expire(origin.elapsed().as_millis() as u64),
            read = port.async_io(tokio::io::Interest::READABLE, |p| (&p.file).read(&mut input)) => {
                let n = read?;
                if n == 0 { return Err("disconnected".into()); }
                session.upload(&input[..n], origin.elapsed().as_millis() as u64, number, token).await?;
            }
            incoming = async { session.ws.as_mut().unwrap().next().await }, if session.ws.is_some() => {
                let Some(msg) = incoming else { return Ok(()) };
                let msg = msg?;
                if msg.is_close() { return Ok(()); }
                session.download(msg, &port, &mut wire).await?;
            }
        }
    }
}

// Restart only the transport. Each attempt owns a fresh decoder and requires
// another device hello. Never reconstruct a request from an earlier connection.
async fn supervise(path: &str, number: u16, token: &str, watch: bool) -> Result<()> {
    let mut stop = signal(SignalKind::terminate())?;
    let mut interrupt = signal(SignalKind::interrupt())?;
    let mut delay = Duration::from_millis(250);
    loop {
        let mut session = Session::default();
        let start = Instant::now();
        let outcome = tokio::select! {
            result = run(&mut session, path, number, token) => Some(result),
            _ = interrupt.recv() => None,
            _ = stop.recv() => None,
        };
        session.close().await;
        let Some(result) = outcome else { return Ok(()) };
        if !watch {
            return result;
        }
        if session.link != 0 && start.elapsed() >= Duration::from_secs(10) {
            delay = Duration::from_millis(250);
        }
        eprintln!("passportd event=retry delay_ms={}", delay.as_millis());
        tokio::select! {
            _ = tokio::time::sleep(delay) => (),
            _ = interrupt.recv() => return Ok(()),
            _ = stop.recv() => return Ok(()),
        }
        delay = (delay * 2).min(Duration::from_secs(8));
    }
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> std::process::ExitCode {
    let args: Vec<_> = env::args().collect();
    let result: Result<()> = async {
        let watch = args.len() == 4 && args[3] == "--watch";
        if !watch && args.len() != 3 {
            return Err("arguments".into());
        }
        let mut token = String::new();
        io::stdin().take(257).read_to_string(&mut token)?;
        let token = token.trim_end();
        if !(24..=256).contains(&token.len()) || !token.bytes().all(|b| b.is_ascii_graphic()) {
            return Err("token".into());
        }
        let number = args[2].parse()?;
        if number == 0 {
            return Err("port".into());
        }
        supervise(&args[1], number, token, watch).await
    }
    .await;
    if result.is_err() {
        eprintln!("USB replay bridge stopped. Check the serial device and loopback server.");
        std::process::ExitCode::FAILURE
    } else {
        std::process::ExitCode::SUCCESS
    }
}
