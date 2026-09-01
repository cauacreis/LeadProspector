const { default: makeWASocket, useMultiFileAuthState, DisconnectReason, fetchLatestBaileysVersion } = require('@whiskeysockets/baileys');
const pino = require('pino');
const QRCode = require('qrcode-terminal');
const axios = require('axios');
const fs = require('fs');
const path = require('path');

const SESSION_PATH = process.env.SESSION_PATH || './baileys_session';
const PHONE_NUMBER = process.env.PHONE_NUMBER || '';
const PYTHON_BRIDGE_URL = process.env.PYTHON_BRIDGE_URL || 'http://localhost:8000';
const PORT = process.env.PORT || 3001;

const logger = pino({ level: 'silent' });

let sock = null;
let isConnected = false;

async function connectToWhatsApp() {
    const { state, saveCreds } = await useMultiFileAuthState(SESSION_PATH);
    const { version, isLatest } = await fetchLatestBaileysVersion();

    console.log(`Using Baileys v${version.join('.')}, latest: ${isLatest}`);

    sock = makeWASocket({
        version,
        printQRInTerminal: true,
        logger,
        auth: state,
        browser: ['LeadProspector', 'Chrome', '1.0.0'],
    });

    sock.ev.on('creds.update', saveCreds);

    sock.ev.on('connection.update', (update) => {
        const { connection, lastDisconnect, qr } = update;

        if (qr) {
            console.log('\n=== SCAN QR CODE BELOW ===');
            QRCode.generate(qr, { small: true });
            console.log('===========================\n');
        }

        if (connection === 'open') {
            console.log('✅ WhatsApp connected!');
            isConnected = true;
        }

        if (connection === 'close') {
            const shouldReconnect = lastDisconnect?.error?.output?.statusCode !== DisconnectReason.loggedOut;
            console.log(`❌ Connection closed: ${lastDisconnect?.error?.message}, reconnect: ${shouldReconnect}`);
            isConnected = false;
            if (shouldReconnect) {
                setTimeout(connectToWhatsApp, 5000);
            }
        }
    });

    sock.ev.on('messages.upsert', async ({ messages, type }) => {
        if (type !== 'notify') return;

        for (const msg of messages) {
            if (!msg.message || msg.key.fromMe) continue;

            const from = msg.key.remoteJid.replace('@s.whatsapp.net', '');
            const text = getMessageText(msg);

            if (text) {
                console.log(`📨 Message from ${from}: ${text}`);
                await handleIncomingMessage(from, text, msg);
            }
        }
    });

    process.stdin.on('data', async (data) => {
        try {
            const input = data.toString().trim();
            if (!input) return;

            const cmd = JSON.parse(input);
            await handleCommand(cmd);
        } catch (e) {
            // Ignore non-JSON input
        }
    });
}

function getMessageText(msg) {
    if (msg.message.conversation) return msg.message.conversation;
    if (msg.message.extendedTextMessage) return msg.message.extendedTextMessage.text;
    if (msg.message.imageMessage) return msg.message.imageMessage.caption;
    if (msg.message.videoMessage) return msg.message.videoMessage.caption;
    if (msg.message.documentMessage) return msg.message.documentMessage.caption;
    return null;
}

async function handleIncomingMessage(from, text, msg) {
    try {
        await axios.post(`${PYTHON_BRIDGE_URL}/webhook/whatsapp`, {
            from: from,
            text: text,
            message_id: msg.key.id,
            timestamp: msg.messageTimestamp,
            push_name: msg.pushName,
        }, { timeout: 5000 });
    } catch (error) {
        console.error('Failed to forward message to Python:', error.message);
    }
}

async function handleCommand(cmd) {
    if (!sock || !isConnected) {
        console.error('Not connected to WhatsApp');
        return;
    }

    switch (cmd.type) {
        case 'send':
            await sendMessage(cmd.to, cmd.message);
            break;
        case 'send_media':
            await sendMedia(cmd.to, cmd.media_path, cmd.caption);
            break;
        default:
            console.log('Unknown command:', cmd.type);
    }
}

async function sendMessage(to, message) {
    try {
        const jid = to.includes('@') ? to : `${to}@s.whatsapp.net`;
        await sock.sendMessage(jid, { text: message });
        console.log(`✅ Sent to ${to}: ${message.substring(0, 50)}...`);
    } catch (error) {
        console.error(`❌ Failed to send to ${to}:`, error.message);
    }
}

async function sendMedia(to, mediaPath, caption = '') {
    try {
        const jid = to.includes('@') ? to : `${to}@s.whatsapp.net`;
        const ext = path.extname(mediaPath).toLowerCase();

        let mediaType = 'document';
        if (['.jpg', '.jpeg', '.png', '.gif', '.webp'].includes(ext)) mediaType = 'image';
        else if (['.mp4', '.mov', '.avi'].includes(ext)) mediaType = 'video';
        else if (['.mp3', '.wav', '.ogg', '.opus'].includes(ext)) mediaType = 'audio';

        const media = fs.readFileSync(mediaPath);
        await sock.sendMessage(jid, {
            [mediaType]: media,
            caption: caption,
            mimetype: getMimeType(ext),
        });
        console.log(`✅ Sent ${mediaType} to ${to}`);
    } catch (error) {
        console.error(`❌ Failed to send media to ${to}:`, error.message);
    }
}

function getMimeType(ext) {
    const types = {
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.gif': 'image/gif',
        '.webp': 'image/webp',
        '.mp4': 'video/mp4',
        '.mov': 'video/quicktime',
        '.mp3': 'audio/mpeg',
        '.wav': 'audio/wav',
        '.ogg': 'audio/ogg',
        '.opus': 'audio/opus',
        '.pdf': 'application/pdf',
    };
    return types[ext] || 'application/octet-stream';
}

console.log('🚀 Starting LeadProspector WhatsApp Bot...');
connectToWhatsApp();

process.on('SIGINT', async () => {
    console.log('\n👋 Shutting down...');
    if (sock) await sock.logout();
    process.exit(0);
});