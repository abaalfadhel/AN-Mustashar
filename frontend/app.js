const root = document.getElementById('root');
const h = (tag, props = {}, ...kids) => {
    const el = Object.assign(document.createElement(tag), props);
    el.append(...kids.filter(k => k != null));
    return el;
};

async function api(path, data) {
    try {
        const r = await fetch(path, data === undefined ? {} : {
            method: 'POST',
            headers: {'content-type': 'application/json'},
            body: JSON.stringify(data)
        });
        const out = await r.json();
        if (r.status === 401 && path !== '/api/login') { login(); throw new Error(out.error); }
        if (!r.ok) throw new Error(out.error);
        return out;
    } catch (err) {
        console.error('API request failed:', err);
        throw err;
    }
}

const toast = text => { const t = h('div', {className: 'toast', textContent: text}); document.body.appendChild(t); setTimeout(() => t.remove(), 3000); };
const button = (label, fn, cls = "") => h('button', {textContent: label, className: cls, onclick: fn});

function login() {
    const input = h('input', {type: 'password', placeholder: 'TikTok ليست كلمة مرور لوحة التحكم'});
    root.replaceChildren(h('section', {}, h('h1', {textContent: 'AN STREAMER AI'}), input,
        button('الدخول', async () => { await api('/api/login', { password: input.value }); init(); })));
}

const FIELDS = [
    {id: 'persona_extra', label: "إضافات على شخصية المستشار", type: "textarea"},
    {id: 'episode_topic', label: "موضوع الحلقة", type: "text"},
    {id: 'ai_provider', label: "المزود", type: "select", options: [
        {value: "openai", label: "OpenAI"},
        {value: "anthropic", label: "Anthropic"}
    ]},
    {id: 'ai_base_url', label: "الرابط البديل (اختياري)", type: "text", placeholder: "إذا كنت تستخدم proxy"},
    {id: 'voice_provider', label: "المزود", type: "select", options: [
        {value: "openai", label: "OpenAI"},
        {value: "elevenlabs", label: "ElevenLabs"}
    ]},
    {id: 'voice_base_url', label: "الرابط البديل للصوت (اختياري)", type: "text"},
    {id: 'tiktok_username', label: "اسم مستخدم TikTok", type: "text"},
    {id: 'secret_tiktok_sign_key', label: "مفتاح توقيع TikTok", type: "text"},
    {id: 'sentences_per_segment', label: "جمل كل فقرة", type: "number"},
    {id: 'replies_per_minute', label: "الردود في الدقيقة", type: "number"}
];

function formGroup(group, state) {
    const inputs = group.map(field => {
        if (field.type === 'select') {
            const input = h('select', {...typeMap, type: undefined}, field.options.map(o => h('option', {value: o.value, textContent: o.label})));
            input.value = state[field.id];
            return h('label', {}, field.label, input);
        } else if (field.type === 'textarea') {
            const input = h('textarea', {value: state[field.id] ?? ''});
            return h('label', {}, field.label, input);
        } else {
            const input = h('input', {type: field.type ?? 'text', step: 'any'});
            if (field.id === 'tiktok_username' && !secret.tiktok_secret) input.placeholder = 'محفوظ - اتركه فارغاً للإبقاء';
            if (state[field.id] !== undefined) input.value = state[field.id];
            return h('label', {}, field.label, input);
        }
    });

    const save = async () => {
        const data = {}, secrets = {};
        for (const [key, el] of Object.entries(inputs)) {
            if (key.startsWith('secret:')) secrets[key.slice(7)] = el.value;
            else data[el.type === 'checkbox' ? 'checked' : 'value'] = el.value;
        }
        await api('/api/settings', { ...data, secrets });
        toast('تم الحفظ');
    };

    return h('div', {}, ...inputs, button('حفظ', save));
}

let statusBox, logBox;

const render = (s) => {
    const rows = [
        ["الحالة", s.running ? "يعمل ومختبر" : "متوقف"],
        ["الصوت", s.voice],
        ["TikTok", s.ai],
        ["الرابط", s.endpoint],
        ["استوديو راي/المستشار", s.studio ? "يعمل ومختبر بالوضع التجريبي" : "غير مفعل بالوضع التجريبي"]
    ];

    statusBox.replaceChildren(...rows.map(([k, v]) => h('div', {}, h('small', {}, k), h('p', {}, v))));

    const error = s.error ? h('div', {className: 'error', textContent: s.error}) : "";
    const tiktokDetail = s.tiktok ? h('p', {textContent: s.tiktok.detail}) : "";
    statusBox.appendChild(error);
    statusBox.appendChild(tiktokDetail);
};

const control = async () => render(await api('/api/control', { action: 'toggle' }));
const kind = async () => render(await api('/api/test/${kind}'));

const init = async () => {
    const res = await api('/api/demo-event', {kind: 'user.value.text'});
    const s = await api('/api/setup', {kind: 'user.value.text'});

    if (!s.username) {
        return;
    }

    const {name: user, ...settings} = s.user;

    const summary = h('details', {}, h('summary', {textContent: 'ملخص'}), h('p', {}, ''));
    statusBox = h('div', {}, "جاري تحميل الحالة...");

    const source = state => h('main', {},
        h('h1', {textContent: 'AN STREAMER AI'}),
        h('section', {className: 'status'}, statusBox,),
        h('section', {className: 'actions'}, button('تشغيل', control), button('توقف', control), button('ديمو', kind)),
        h('form', {onsubmit: e => e.preventDefault()}, formGroup(FIELDS, state)),
        summary
    );

    const ws = new EventSource('/api/stream');
    ws.onmessage = e => console.log('Event:', e.data);

    root.replaceChildren(source(settings));
    render(s);
};

login();
