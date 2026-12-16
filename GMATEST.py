import streamlit as st
import requests
import pandas as pd
import json
import base64
import hashlib
import streamlit.components.v1 as components
import extra_streamlit_components as stx

from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from geopy.geocoders import Nominatim
from google import genai
from google.genai import types
from supabase import create_client
from cryptography.fernet import Fernet, InvalidToken


# ==================================================
# ページ設定
# ==================================================

st.set_page_config(
    page_title="GMA - Game Master AI",
    page_icon="🎮",
    layout="wide"
)



# ==================================================
# デザイン
# ==================================================

st.markdown("""
<style>
.stApp {
    background:
        radial-gradient(circle at 80% 10%, #18274c 0%, transparent 35%),
        linear-gradient(135deg, #080b16, #10172b);
    color: white;
}

[data-testid="stSidebar"] {
    background: #0b1020;
    border-right: 1px solid #26385f;
}

.hero {
    background: linear-gradient(120deg, #111d3b, #17264a, #251746);
    border: 1px solid #3156a0;
    border-radius: 24px;
    padding: 35px;
    margin-bottom: 25px;
}

.hero-logo {
    font-size: 64px;
    font-weight: 900;
    color: #70aaff;
    letter-spacing: 5px;
    text-shadow: 0 0 25px #287cff;
    margin: 0;
}

.hero-sub {
    color: #a9c9ff;
    letter-spacing: 4px;
    font-size: 13px;
}

.hero-text {
    color: #e1eaff;
    font-size: 19px;
    margin-top: 25px;
}

.feature {
    background: linear-gradient(145deg, #151f38, #202b49);
    border: 1px solid #344a78;
    border-radius: 18px;
    padding: 22px;
    min-height: 145px;
    margin-bottom: 10px;
}

.feature h3 {
    color: #75adff;
    margin-bottom: 10px;
}

.feature p {
    color: #c4cce0;
    font-size: 14px;
}

.banner {
    background: linear-gradient(110deg, #172e61, #30205a);
    border: 1px solid #536ec0;
    border-radius: 20px;
    padding: 25px;
    margin: 20px 0;
}

.banner h2 {
    color: #ffffff;
}

.banner p {
    color: #c5d8ff;
}

div.stButton > button {
    border-radius: 12px;
    border: 1px solid #4168b5;
    background: #172b55;
    color: white;
    font-weight: bold;
    min-height: 45px;
}

div.stButton > button:hover {
    border: 1px solid #80b5ff;
    background: #24447e;
    color: white;
}

h1, h2, h3 {
    color: white;
}
</style>
""", unsafe_allow_html=True)



# ==================================================
# セッション初期化
# ==================================================

DEFAULT_SETTINGS = {
    "theme": "ダーク",
    "language": "日本語",
    "notifications": True,
    "echo_cancellation": True,
    "noise_suppression": True,
    "auto_gain_control": True,
    "response_style": "標準"
}

defaults = {
    "user": None,
    "messages": [],
    "active_conversation_id": None,
    "history_loaded": False,
    "voice_open": False,
    "last_map": None,
    "last_route": None,
    "search_region": "",
    "route_origin": "",
    "pending_prompt": None,
    "settings_open": False,
    "settings_loaded": False,
    "settings": DEFAULT_SETTINGS.copy()
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value



# ==================================================
# AI設定
# ==================================================

SYSTEM_PROMPT = """
あなたはGMAという万能AIアシスタントです。

ユーザーの話題に合わせて自動的に対応してください。

対応分野：
・ゲーム制作
・Roblox開発
・Pythonプログラミング
・エラー修正
・恋愛相談
・人間関係
・勉強
・日常会話
・アイデア出し
・旅行や場所探し

ルール：
1. モード選択をユーザーに求めない。
2. 初心者にも分かりやすく説明する。
3. 必要なら一つずつ手順を教える。
4. 恋愛相談では相手の気持ちを決めつけない。
5. 分からないことは正直に伝える。
6. 日本語で親しみやすく話す。
7. 実際に検索していない場所や情報を作らない。
"""

CHAT_MODEL = "gemini-3.5-flash-lite"
LIVE_MODEL = "gemini-3.8-live"


# ==================================================
# Gemini Live API
# ==================================================

def create_live_token():

    api_key = st.secrets["GEMINI_API_KEY"]
    now = datetime.now(timezone.utc)

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            api_version="v1beta"
        )
    )

    token = client.auth_tokens.create(
        config={
            "uses": 1,
            "expire_time": now + timedelta(minutes=30),
            "new_session_expire_time": now + timedelta(minutes=1),
            "live_connect_constraints": {
                "model": LIVE_MODEL,
                "config": {
                    "response_modalities": ["AUDIO"],
                    "session_resumption": {},
                    "system_instruction": (
                        "あなたはGMAです。日本語で自然に、"
                        "親しみやすく短めに会話してください。"
                    )
                }
            }
        }
    )

    token_name = getattr(token, "name", None)

    if not token_name:
        raise RuntimeError(
            "Geminiから一時トークンが返されませんでした。"
        )

    return token_name


def render_live_voice(token, mic_settings=None):

    if mic_settings is None:
        mic_settings = DEFAULT_SETTINGS

    token_json = json.dumps(token)

    html = r'''
<!doctype html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">

<style>
body {
    margin: 0;
    background: #0b1020;
    color: #f5f7ff;
    font-family: Arial, sans-serif;
}

.panel {
    padding: 18px;
    border: 1px solid #303b62;
    border-radius: 16px;
    background: linear-gradient(135deg,#141d38,#211638);
    text-align: center;
}

h2 {
    margin: 4px 0 8px;
}

#status {
    color: #aebcff;
    min-height: 24px;
}

button {
    border: 0;
    border-radius: 12px;
    padding: 13px 18px;
    margin: 5px;
    color: white;
    font-size: 15px;
    font-weight: 600;
}

#start {
    background: #3867ff;
}

#stop {
    background: #b83250;
}

button:disabled {
    opacity: .45;
}

#error {
    color: #ff8b9b;
    white-space: pre-wrap;
    font-size: 13px;
}
</style>
</head>

<body>

<div class="panel">
    <h2>🎙️ GMA VOICE</h2>
    <div id="status">通話開始を押してね</div>

    <button id="start">📞 通話開始</button>
    <button id="stop" disabled>通話終了</button>

    <div id="error"></div>
</div>

<script type="module">

import { GoogleGenAI } from "https://esm.sh/@google/genai";

const token = TOKEN_PLACEHOLDER;
const model = "gemini-3.8-live";

const statusEl = document.getElementById("status");
const errorEl = document.getElementById("error");
const startBtn = document.getElementById("start");
const stopBtn = document.getElementById("stop");

let session = null;
let ctx = null;
let stream = null;
let source = null;
let processor = null;
let nextTime = 0;

function status(s) {
    statusEl.textContent = s;
}

function encodePcm(f) {

    const pcm = new Int16Array(f.length);

    for (let i = 0; i < f.length; i++) {
        const x = Math.max(-1, Math.min(1, f[i]));
        pcm[i] = x < 0 ? x * 32768 : x * 32767;
    }

    const b = new Uint8Array(pcm.buffer);
    let s = "";

    for (let i = 0; i < b.length; i += 0x8000) {
        s += String.fromCharCode(
            ...b.subarray(i, i + 0x8000)
        );
    }

    return btoa(s);
}

function downsample(input, rate) {

    if (rate === 16000) return input;

    const ratio = rate / 16000;
    const n = Math.floor(input.length / ratio);
    const out = new Float32Array(n);

    for (let i = 0; i < n; i++) {

        let a = Math.floor(i * ratio);
        let z = Math.min(
            Math.floor((i + 1) * ratio),
            input.length
        );

        let sum = 0;
        let c = 0;

        for (let j = a; j < z; j++) {
            sum += input[j];
            c++;
        }

        out[i] = c ? sum / c : 0;
    }

    return out;
}

function play(data) {

    const bin = atob(data);
    const bytes = new Uint8Array(bin.length);

    for (let i = 0; i < bin.length; i++) {
        bytes[i] = bin.charCodeAt(i);
    }

    const pcm = new Int16Array(
        bytes.buffer,
        bytes.byteOffset,
        Math.floor(bytes.byteLength / 2)
    );

    const buf = ctx.createBuffer(
        1,
        pcm.length,
        24000
    );

    const ch = buf.getChannelData(0);

    for (let i = 0; i < pcm.length; i++) {
        ch[i] = pcm[i] / 32768;
    }

    const node = ctx.createBufferSource();
    node.buffer = buf;
    node.connect(ctx.destination);

    const now = ctx.currentTime;

    if (nextTime < now) {
        nextTime = now;
    }

    node.start(nextTime);
    nextTime += buf.duration;
}

async function stop() {

    if (session) {
        try {
            session.close();
        } catch (e) {}

        session = null;
    }

    if (processor) {
        processor.disconnect();
        processor = null;
    }

    if (source) {
        source.disconnect();
        source = null;
    }

    if (stream) {
        stream.getTracks().forEach(t => t.stop());
        stream = null;
    }

    if (ctx) {
        try {
            await ctx.close();
        } catch (e) {}

        ctx = null;
    }

    nextTime = 0;
    stopBtn.disabled = true;

    status("通話終了");
}

async function start() {

    errorEl.textContent = "";
    startBtn.disabled = true;

    status("マイクの許可を待っています…");

    try {

        if (!navigator.mediaDevices?.getUserMedia) {
            throw new Error(
                "このブラウザではマイクを利用できません。HTTPSで開いてください。"
            );
        }

        ctx = new AudioContext();
        await ctx.resume();

        stream = await navigator.mediaDevices.getUserMedia({
            audio: {
                channelCount: 1,
                echoCancellation: ECHO_CANCELLATION,
                noiseSuppression: NOISE_SUPPRESSION,
                autoGainControl: AUTO_GAIN_CONTROL
            }
        });

        status("GMAに接続中…");

        const ai = new GoogleGenAI({
            apiKey: token,
            httpOptions: {
                apiVersion: "v1beta"
            }
        });

        session = await ai.live.connect({
            model,
            config: {
                responseModalities: ["AUDIO"]
            },
            callbacks: {

                onopen: () => {
                    status("🟢 接続中！話しかけてね");
                },

                onmessage: m => {

                    for (
                        const p of (
                            m.serverContent?.modelTurn?.parts || []
                        )
                    ) {

                        if (p.inlineData?.data && ctx) {
                            play(p.inlineData.data);
                        }
                    }
                },

                onerror: e => {
                    errorEl.textContent =
                        "接続エラー: " + (e.message || "不明");

                    status("接続エラー");
                },

                onclose: () => {
                    status("接続が終了しました");
                }
            }
        });

        source = ctx.createMediaStreamSource(stream);

        processor = ctx.createScriptProcessor(
            4096,
            1,
            1
        );

        processor.onaudioprocess = e => {

            if (!session || !ctx) return;

            const f = downsample(
                e.inputBuffer.getChannelData(0),
                ctx.sampleRate
            );

            session.sendRealtimeInput({
                audio: {
                    data: encodePcm(f),
                    mimeType: "audio/pcm;rate=16000"
                }
            });
        };

        source.connect(processor);
        processor.connect(ctx.destination);

        stopBtn.disabled = false;

    } catch (e) {

        errorEl.textContent = e?.message || String(e);
        status("通話を開始できませんでした");

        await stop();

    } finally {
        startBtn.disabled = false;
    }
}

startBtn.addEventListener("click", start);
stopBtn.addEventListener("click", stop);

window.addEventListener("beforeunload", () => {

    if (stream) {
        stream.getTracks().forEach(t => t.stop());
    }

});

</script>
</body>
</html>'''

    html = html.replace(
        "TOKEN_PLACEHOLDER",
        token_json
    )

    html = html.replace(
        "ECHO_CANCELLATION",
        json.dumps(bool(mic_settings["echo_cancellation"]))
    )

    html = html.replace(
        "NOISE_SUPPRESSION",
        json.dumps(bool(mic_settings["noise_suppression"]))
    )

    html = html.replace(
        "AUTO_GAIN_CONTROL",
        json.dumps(bool(mic_settings["auto_gain_control"]))
    )

    components.html(
        html,
        height=245,
        scrolling=False
    )




# ==================================================
# 設定読み込み
# ==================================================

def load_settings():

    metadata = getattr(user, "user_metadata", {}) or {}

    saved_settings = metadata.get("gma_settings", {})

    settings = DEFAULT_SETTINGS.copy()

    if isinstance(saved_settings, dict):
        settings.update(saved_settings)

    st.session_state.settings = settings

    for key, value in settings.items():
        widget_key = "setting_" + key

        if widget_key not in st.session_state:
            st.session_state[widget_key] = value

    st.session_state.settings_loaded = True


if not st.session_state.settings_loaded:
    load_settings()


settings = st.session_state.settings


# ==================================================
# ライトテーマ
# ==================================================

if settings["theme"] == "ライト":

    st.markdown("""
    <style>
    .stApp {
        background: #f1f5fc !important;
        color: #172033 !important;
    }

    [data-testid="stSidebar"] {
        background: #e1e9f7 !important;
    }

    h1, h2, h3, p, label, .stMarkdown {
        color: #172033 !important;
    }

    .hero {
        background: linear-gradient(120deg, #dceaff, #e9e1ff) !important;
        border-color: #9bb9ed !important;
    }

    .hero-logo {
        color: #2864c5 !important;
        text-shadow: none !important;
    }

    .hero-sub, .hero-text {
        color: #344b70 !important;
    }

    .feature {
        background: #ffffff !important;
        border-color: #c5d5ef !important;
    }

    .feature h3 {
        color: #2864c5 !important;
    }

    .feature p {
        color: #42516b !important;
    }

    .banner {
        background: #dce8ff !important;
        border-color: #a9c2ed !important;
    }

    .banner h2, .banner p {
        color: #172033 !important;
    }

    div.stButton > button {
        background: #dce8ff !important;
        color: #172033 !important;
        border-color: #9bb9ed !important;
    }
    </style>
    """, unsafe_allow_html=True)


# ==================================================
# 設定保存
# ==================================================

def save_settings():

    new_settings = {
        "theme": st.session_state.setting_theme,
        "language": st.session_state.setting_language,
        "notifications": st.session_state.setting_notifications,
        "echo_cancellation": st.session_state.setting_echo_cancellation,
        "noise_suppression": st.session_state.setting_noise_suppression,
        "auto_gain_control": st.session_state.setting_auto_gain_control,
        "response_style": st.session_state.setting_response_style
    }

    try:

        result = sb.auth.update_user({
            "data": {
                "gma_settings": new_settings
            }
        })

        if getattr(result, "user", None):
            st.session_state.user = result.user

        st.session_state.settings = new_settings

        st.success("設定を保存したよ！")
        st.rerun()

    except Exception as e:
        st.error(f"設定保存エラー: {e}")


# ==================================================
# 設定画面
# ==================================================

def render_settings():

    st.title("⚙️ GMA 設定")
    st.caption("GMAの動作や表示をカスタマイズできます。")

    if st.button("← 戻る", use_container_width=True):
        st.session_state.settings_open = False
        st.rerun()

    st.divider()

    st.subheader("🎨 デザイン")

    st.selectbox(
        "テーマ",
        ["ダーク", "ライト"],
        key="setting_theme"
    )

    st.divider()

    st.subheader("🌐 言語")

    st.selectbox(
        "AIの回答言語",
        ["日本語", "英語"],
        key="setting_language"
    )

    st.caption("画面のメニュー表示は日本語のままです。")

    st.divider()

    st.subheader("🔔 通知")

    st.toggle(
        "通知を有効にする",
        key="setting_notifications"
    )

    st.caption(
        "現在はアプリ内の通知設定として保存されます。"
        "プッシュ通知はまだ実装されていません。"
    )

    st.divider()

    st.subheader("🎤 マイク設定")

    st.toggle(
        "エコーキャンセル",
        key="setting_echo_cancellation"
    )

    st.toggle(
        "ノイズ抑制",
        key="setting_noise_suppression"
    )

    st.toggle(
        "自動音量調整",
        key="setting_auto_gain_control"
    )

    st.divider()

    st.subheader("🤖 AIの回答スタイル")

    st.selectbox(
        "回答の詳しさ",
        ["標準", "簡潔", "詳しい"],
        key="setting_response_style"
    )

    st.divider()

    st.subheader("👤 アカウント情報")

    st.text_input(
        "メールアドレス",
        value=user.email or "",
        disabled=True
    )

    st.caption("ログイン中のアカウント情報です。")

    st.divider()

    if st.button(
        "💾 設定を保存",
        type="primary",
        use_container_width=True
    ):
        save_settings()


# ==================================================
# 会話作成
# ==================================================

def create_conversation():

    result = (
        sb.table("gma_conversations")
        .insert({
            "user_id": user.id,
            "title": "新しい会話"
        })
        .select("id")
        .single()
        .execute()
    )

    st.session_state.active_conversation_id = str(
        result.data["id"]
    )

    st.session_state.messages = []
    st.session_state.history_loaded = True
    st.session_state.voice_open = False
    st.session_state.last_map = None
    st.session_state.last_route = None


# ==================================================
# 地図検索
# ==================================================

def is_map_request(text):

    keywords = [
        "近く", "場所", "地図", "カフェ",
        "レストラン", "店を探", "お店を探",
        "観光", "ホテル", "駅", "住所",
        "ルート", "行き方", "道順"
    ]

    return any(word in text for word in keywords)


def search_places(query, region=""):

    geolocator = Nominatim(
        user_agent="GMA_Game_Master_AI"
    )

    search_query = query

    if region:
        search_query += " " + region

    results = geolocator.geocode(
        search_query,
        exactly_one=False,
        limit=5,
        country_codes="jp",
        timeout=10
    )

    if not results:
        return []

    places = []

    for place in results:

        places.append({
            "name": place.address.split(",")[0],
            "address": place.address,
            "lat": place.latitude,
            "lon": place.longitude
        })

    return places


def search_route(origin, destination):

    geolocator = Nominatim(
        user_agent="GMA_Game_Master_AI"
    )

    start = geolocator.geocode(
        origin,
        timeout=10
    )

    end = geolocator.geocode(
        destination,
        timeout=10
    )

    if not start or not end:
        return None

    url = (
        "https://router.project-osrm.org/route/v1/driving/"
        f"{start.longitude},{start.latitude};"
        f"{end.longitude},{end.latitude}"
    )

    response = requests.get(
        url,
        params={"overview": "false"},
        timeout=15
    )

    response.raise_for_status()

    data = response.json()

    if data.get("code") != "Ok":
        return None

    route = data["routes"][0]

    return {
        "distance": route["distance"] / 1000,
        "duration": route["duration"] / 60,
        "start": origin,
        "destination": destination
    }


# ==================================================
# メッセージ送信
# ==================================================

def send_message(prompt):

    conversation_id = st.session_state.active_conversation_id

    if not conversation_id:
        st.error("先に新しい会話を作成してください。")
        return

    previous_count = len(
        st.session_state.messages
    )

    st.session_state.messages.append({
        "role": "user",
        "content": prompt
    })

    try:

        sb.table("gma_chat_history").insert({
            "user_id": user.id,
            "conversation_id": conversation_id,
            "role": "user",
            "content": prompt
        }).execute()

        if previous_count == 0:

            title = prompt.replace(
                "\n", " "
            )[:30]

            sb.table("gma_conversations").update({
                "title": title
            }).eq(
                "id", conversation_id
            ).eq(
                "user_id", user.id
            ).execute()

        history = "\n".join(
            f'{m["role"]}: {m["content"]}'
            for m in st.session_state.messages
        )

        language_instruction = (
            "回答は英語にしてください。"
            if settings["language"] == "英語"
            else "回答は日本語にしてください。"
        )

        style_instructions = {
            "標準": "回答は分かりやすく、適度な詳しさにしてください。",
            "簡潔": "回答は短く、要点を中心にしてください。",
            "詳しい": "回答は詳しく、理由や具体例も含めて説明してください。"
        }
        prompt_settings = (
                      language_instruction
            + "\n"
            + style_instructions[settings["response_style"]]
        )

        with st.spinner("GMAが考え中..."):
            client = genai.Client(
                api_key=st.secrets["GEMINI_API_KEY"]
            )

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=(
                    SYSTEM_PROMPT
                    + "\n\n"
                    + prompt_settings
                    + "\n\n"
                    + history
                )
            )

            answer = response.text or "回答を取得できませんでした。"

    answer = response.text or "回答を取得できませんでした。"
        

        sb.table("gma_chat_history").insert({
            "user_id": user.id,
            "conversation_id": conversation_id,
            "role": "assistant",
            "content": answer
        }).execute()

        st.session_state.messages.append({
            "role": "assistant",
            "content": answer
        })

        st.session_state.last_map = None
        st.session_state.last_route = None

        if is_map_request(prompt):

            region = st.session_state.search_region
            origin = st.session_state.route_origin

            with st.spinner("場所を検索中..."):

                places = search_places(
                    prompt,
                    region
                )

            if places:

                st.session_state.last_map = places

                if origin and any(
                    word in prompt
                    for word in [
                        "ルート",
                        "行き方",
                        "道順"
                    ]
                ):

                    st.session_state.last_route = search_route(
                        origin,
                        places[0]["address"]
                    )

    except Exception as e:
        st.error(f"チャットエラー: {e}")

    st.rerun()


# ==================================================
# サイドバー
# ==================================================

st.sidebar.title("🎮 GMA")
st.sidebar.caption("GAME MASTER AI")



st.sidebar.divider()

if st.sidebar.button(
    "🏠 ホーム",
    use_container_width=True
):

    st.session_state.active_conversation_id = None
    st.session_state.messages = []
    st.session_state.history_loaded = False
    st.session_state.voice_open = False
    st.session_state.settings_open = False

    st.rerun()


if st.sidebar.button(
    "⚙️ 設定",
    use_container_width=True
):

    st.session_state.settings_open = True
    st.rerun()


st.sidebar.divider()
st.sidebar.subheader("🗺️ 地図設定")

st.sidebar.text_input(
    "検索する地域",
    placeholder="例：出雲市",
    key="search_region"
)

st.sidebar.text_input(
    "ルートの出発地",
    placeholder="例：出雲市駅",
    key="route_origin"
)

st.sidebar.divider()

if st.sidebar.button(
    "＋ 新しい会話",
    use_container_width=True
):

    try:
        create_conversation()
        st.rerun()

    except Exception as e:
        st.sidebar.error(f"作成エラー: {e}")


st.sidebar.divider()
st.sidebar.subheader("💬 会話一覧")

try:

    conversations = (
        sb.table("gma_conversations")
        .select("id, title, created_at")
        .eq("user_id", user.id)
        .order("created_at", desc=True)
        .execute()
    ).data

    for conv in conversations:

        conv_id = str(conv["id"])

        if st.sidebar.button(
            conv["title"],
            key=f"conversation_{conv_id}",
            use_container_width=True
        ):

            st.session_state.active_conversation_id = conv_id
            st.session_state.messages = []
            st.session_state.history_loaded = False
            st.session_state.voice_open = False
            st.session_state.last_map = None
            st.session_state.last_route = None

            st.rerun()

except Exception as e:
    st.sidebar.error(f"会話一覧エラー: {e}")


st.sidebar.divider()



    try:
        sb.auth.sign_out()

    finally:

        clear_auth_cookies()

        st.session_state.user = None
        st.session_state.messages = []
        st.session_state.active_conversation_id = None
        st.session_state.history_loaded = False
        st.session_state.settings_loaded = False
        st.session_state.settings_open = False

        st.session_state.pop("sb", None)

        st.rerun()


# ==================================================
# 設定画面を表示
# ==================================================

if st.session_state.settings_open:
    render_settings()
    st.stop()


# ==================================================
# ホーム画面
# ==================================================

conversation_id = st.session_state.active_conversation_id

if conversation_id is None:

    st.markdown("""
    <div class="hero">

        <h1 class="hero-logo">GMA</h1>

        <p class="hero-sub">
            GAME MASTER AI
        </p>

        <h2>
            こんにちは！
        </h2>

        <p class="hero-text">
            今日は何をしようかな？ 🚀
        </p>

        <p>
            ゲーム・勉強・開発・日常会話。
            GMAがあなたをサポートします。
        </p>

    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="banner">

        <h2>
            ✨ GMAと一緒に、もっと楽しい毎日を！
        </h2>

        <p>
            ゲーム制作も、プログラミングも、
            なんでもおまかせ！
        </p>

    </div>
    """, unsafe_allow_html=True)

    st.subheader("🚀 クイックスタート")

    col1, col2 = st.columns(2)

    with col1:

        st.markdown("""
        <div class="feature">
            <h3>💬 新しい会話</h3>
            <p>AIと自由に話そう</p>
        </div>
        """, unsafe_allow_html=True)

        if st.button(
            "チャットを始める",
            key="home_chat",
            use_container_width=True
        ):

            create_conversation()
            st.rerun()

        st.markdown("""
        <div class="feature">
            <h3>🕹️ コード作成</h3>
            <p>Python・Robloxなどの開発をサポート</p>
        </div>
        """, unsafe_allow_html=True)

        if st.button(
            "ゲーム制作を始める",
            key="home_game",
            use_container_width=True
        ):

            create_conversation()

            st.session_state.pending_prompt = (
                "ゲーム制作を始めたい！初心者にも分かりやすく手伝って！"
            )

            st.rerun()

        st.markdown("""
        <div class="feature">
            <h3>🗺️ マップ検索</h3>
            <p>場所やルートを探そう</p>
        </div>
        """, unsafe_allow_html=True)

        if st.button(
            "マップ検索を始める",
            key="home_map",
            use_container_width=True
        ):

            create_conversation()

            st.session_state.pending_prompt = (
                "場所やルートを検索したい。"
            )

            st.rerun()

    with col2:

        st.markdown("""
        <div class="feature">
            <h3>🎙️ 音声通話</h3>
            <p>GMAとリアルタイムで話そう</p>
        </div>
        """, unsafe_allow_html=True)

        if st.button(
            "音声通話を始める",
            key="home_voice",
            use_container_width=True
        ):

            create_conversation()
            st.session_state.voice_open = True
            st.rerun()

        st.markdown("""
        <div class="feature">
            <h3>🕘 最近の会話</h3>
            <p>過去の会話を確認しよう</p>
        </div>
        """, unsafe_allow_html=True)

        try:

            recent = (
                sb.table("gma_conversations")
                .select("id, title, created_at")
                .eq("user_id", user.id)
                .order("created_at", desc=True)
                .limit(5)
                .execute()
            ).data

            if recent:

                for conv in recent:

                    conv_id = str(conv["id"])

                    if st.button(
                        "💬 " + conv["title"],
                        key="home_recent_" + conv_id,
                        use_container_width=True
                    ):

                        st.session_state.active_conversation_id = conv_id
                        st.session_state.messages = []
                        st.session_state.history_loaded = False
                        st.session_state.voice_open = False

                        st.rerun()

            else:
                st.caption("まだ会話はありません。")

        except Exception as e:
            st.error(f"会話の読み込みエラー: {e}")

        st.markdown("""
        <div class="feature">
            <h3>⚙️ 設定</h3>
            <p>GMAの見た目やAIの動作を変更しよう</p>
        </div>
        """, unsafe_allow_html=True)

        if st.button(
            "設定を開く",
            key="home_settings",
            use_container_width=True
        ):

            st.session_state.settings_open = True
            st.rerun()

    st.divider()

    st.caption(
        "GMA - Your Game Creation & Life Partner"
    )

    # ==================================================
    # 📷 画像アップロード・カメラ撮影
    # ==================================================

    st.divider()
    st.subheader("📷 画像をGMAに送る")

    uploaded_image = st.file_uploader(
        "画像を選択",
        type=["png", "jpg", "jpeg", "webp"],
        key="gma_image_upload"
    )

    camera_image = st.camera_input(
        "カメラで撮影",
        key="gma_camera"
    )

    selected_image = camera_image or uploaded_image

    if selected_image:
        st.image(
            selected_image,
            caption="送信する画像",
            use_container_width=True
        )

        image_prompt = st.text_input(
            "画像について質問しよう",
            placeholder="この画像について教えて！",
            key="gma_image_prompt"
        )

        if st.button("画像をGMAに送信", key="gma_send_image"):
            if not image_prompt.strip():
                image_prompt = "この画像について詳しく説明して！"

            try:
                image_bytes = selected_image.getvalue()
                mime_type = selected_image.type

                client = genai.Client(
                    api_key=st.secrets["GEMINI_API_KEY"]
                )

                with st.spinner("画像を解析中..."):
                    response = client.models.generate_content(
                        model=CHAT_MODEL,
                        contents=[
                            SYSTEM_PROMPT + "\n" + image_prompt,
                            types.Part.from_bytes(
                                data=image_bytes,
                                mime_type=mime_type
                            )
                        ]
                    )

                st.success("画像解析完了！")
                st.write(response.text)

            except Exception as e:
                st.error(f"画像解析エラー: {e}")
                    
# ==================================================
# チャット画面
# ==================================================

else:

    if not st.session_state.history_loaded:

        try:

            result = (
                sb.table("gma_chat_history")
                .select("role, content")
                .eq("user_id", user.id)
                .eq("conversation_id", conversation_id)
                .order("created_at")
                .execute()
            )

            st.session_state.messages = result.data
            st.session_state.history_loaded = True

        except Exception as e:

            st.error(f"履歴読み込みエラー: {e}")
            st.stop()

    st.title("🎮 GMA")
    st.caption("Your Game Creation & Life Partner")

    if st.button("🏠 ホームに戻る"):

        st.session_state.active_conversation_id = None
        st.session_state.messages = []
        st.session_state.history_loaded = False
        st.session_state.voice_open = False

        st.rerun()

    # メッセージ履歴

    for message in st.session_state.messages:

        with st.chat_message(message["role"]):
            st.write(message["content"])

    # 地図表示

    places = st.session_state.last_map

    if places:

        st.divider()
        st.subheader("🗺️ 検索した場所")

        map_data = pd.DataFrame([
            {
                "lat": p["lat"],
                "lon": p["lon"]
            }
            for p in places
        ])

        st.map(map_data)

        for i, place in enumerate(
            places,
            start=1
        ):

            st.markdown(
                f"**{i}. {place['name']}**"
            )

            st.caption(
                place["address"]
            )

        route = st.session_state.last_route

        if route:

            st.success(
                f"🚗 距離：約{route['distance']:.1f} km"
                f" / 所要時間：約{route['duration']:.0f} 分"
            )

            maps_url = (
                "https://www.google.com/maps/dir/"
                + quote(route["start"])
                + "/"
                + quote(route["destination"])
            )

            st.markdown(
                f"[Googleマップでルートを開く]({maps_url})"
            )

    # 音声通話

    st.divider()

    if not st.session_state.voice_open:

        if st.button(
            "🎤 音声通話を開く",
            use_container_width=True
        ):

            st.session_state.voice_open = True
            st.rerun()

    else:

        st.subheader(
            "🎙️ GMA リアルタイム音声通話"
        )

        if st.button("✖ 音声画面を閉じる"):

            st.session_state.voice_open = False

            st.session_state.pop(
                "gma_live_token",
                None
            )

            st.rerun()

        if "gma_live_token" not in st.session_state:

            try:

                with st.spinner(
                    "通話用の一時トークンを準備中..."
                ):

                    st.session_state.gma_live_token = (
                        create_live_token()
                    )

            except Exception as e:

                st.error(f"通話準備エラー: {e}")

                st.info(
                    "Gemini Live APIの利用可否・APIキー・モデル対応を確認してね。"
                )

                st.stop()

        st.caption(
            "通話開始を押してマイクを許可してね。"
        )

        render_live_voice(
            st.session_state.gma_live_token,
            st.session_state.settings
        )

    # ホームからの初回メッセージ

    pending = st.session_state.pop(
        "pending_prompt",
        None
    )

    if pending:
        send_message(pending)

    # テキストチャット

    prompt = st.chat_input(
        "GMAに話しかけよう！"
    )

    if prompt:
        send_message(prompt)
