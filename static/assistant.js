(() => {
    const form = document.getElementById('assistant-form');
    if (!form) return;

    const input = document.getElementById('assistant-question');
    const sendButton = document.getElementById('assistant-send');
    const loading = document.getElementById('assistant-loading');
    const errorBox = document.getElementById('assistant-error');
    const thread = document.getElementById('assistant-thread');
    const emptyState = document.getElementById('assistant-empty');

    function showError(message, needsLogin = false) {
        errorBox.replaceChildren();
        errorBox.hidden = false;
        errorBox.append(document.createTextNode(message));
        if (needsLogin) {
            errorBox.append(document.createTextNode(' '));
            const link = document.createElement('a');
            link.href = '/login?next=%2Fassistant';
            link.textContent = 'Sign in again';
            errorBox.append(link);
        }
    }

    function appendMessage(role, text) {
        const article = document.createElement('article');
        article.className = `chat-message ${role}`;
        const avatar = document.createElement('span');
        avatar.className = 'message-avatar';
        avatar.setAttribute('aria-hidden', 'true');
        avatar.innerHTML = role === 'user' ? '<i class="fas fa-user"></i>' : '<i class="fas fa-book-medical"></i>';
        const content = document.createElement('div');
        content.className = 'message-content';
        const label = document.createElement('span');
        label.className = 'message-label';
        label.textContent = role === 'user' ? 'You' : 'Educational assistant';
        content.append(label);
        if (text !== null) {
            const paragraph = document.createElement('p');
            paragraph.textContent = text;
            content.append(paragraph);
        }
        if (role === 'user') article.append(content, avatar);
        else article.append(avatar, content);
        thread.append(article);
        thread.scrollTop = thread.scrollHeight;
        return content;
    }

    function appendList(content, heading, values) {
        if (!Array.isArray(values) || values.length === 0) return;
        const title = document.createElement('h4');
        title.textContent = heading;
        const list = document.createElement('ul');
        values.forEach((value) => {
            const item = document.createElement('li');
            item.textContent = value;
            list.append(item);
        });
        content.append(title, list);
    }

    function renderAnswer(data) {
        const content = appendMessage('assistant', null);
        ['summary', 'prediction_explanation'].forEach((key) => {
            if (typeof data[key] !== 'string' || !data[key]) return;
            const paragraph = document.createElement('p');
            paragraph.textContent = data[key];
            content.append(paragraph);
        });
        appendList(content, 'Helpful context', data.next_steps);
        appendList(content, 'Limitations', data.model_limitations);

        if (Array.isArray(data.sources) && data.sources.length) {
            const heading = document.createElement('h4');
            heading.textContent = 'Sources';
            const list = document.createElement('div');
            list.className = 'source-list';
            data.sources.forEach((source) => {
                if (!source || typeof source.title !== 'string' || typeof source.url !== 'string') return;
                let url;
                try { url = new URL(source.url); } catch (_) { return; }
                if (!['http:', 'https:'].includes(url.protocol)) return;
                const link = document.createElement('a');
                link.className = 'source-link';
                link.href = url.href;
                link.target = '_blank';
                link.rel = 'noopener noreferrer';
                link.textContent = source.title;
                const icon = document.createElement('i');
                icon.className = 'fas fa-arrow-up-right-from-square';
                icon.setAttribute('aria-hidden', 'true');
                link.append(' ', icon);
                list.append(link);
            });
            if (list.childElementCount) content.append(heading, list);
        } else {
            const note = document.createElement('p');
            note.textContent = 'No matching local source citations were found for this response.';
            content.append(note);
        }

        if (typeof data.medical_disclaimer === 'string') {
            const disclaimer = document.createElement('p');
            disclaimer.className = 'message-disclaimer';
            disclaimer.textContent = data.medical_disclaimer;
            content.append(disclaimer);
        }
        thread.scrollTop = thread.scrollHeight;
    }

    async function readJson(response) {
        let payload;
        try { payload = await response.json(); } catch (_) { payload = null; }
        if (!response.ok || !payload || payload.success !== true) {
            const code = payload?.error?.code || 'NETWORK_ERROR';
            const message = payload?.error?.message || 'The service could not complete your request.';
            const error = new Error(message);
            error.code = code;
            error.status = response.status;
            throw error;
        }
        return payload.data;
    }

    async function getCsrfToken() {
        const response = await fetch('/api/v1/csrf-token', {
            headers: { Accept: 'application/json' },
            credentials: 'same-origin'
        });
        return readJson(response).then((data) => data.csrf_token);
    }

    async function ask(question, token, retry = true) {
        const response = await fetch('/api/v1/ai/ask', {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                'X-CSRF-Token': token
            },
            body: JSON.stringify({ question })
        });
        if (response.status === 403 && retry) {
            const refreshed = await getCsrfToken();
            return ask(question, refreshed, false);
        }
        return readJson(response);
    }

    function messageForError(error) {
        if (error.status === 401 || error.code === 'UNAUTHENTICATED') {
            return { text: 'Your sign-in session has ended. Sign in to continue.', login: true };
        }
        if (error.status === 429 || ['RATE_LIMITED', 'AI_RATE_LIMITED'].includes(error.code)) {
            return { text: 'The AI request limit has been reached. Please wait a little and try again.' };
        }
        if (error.code === 'CSRF_FAILED' || error.status === 403) {
            return { text: 'The security token could not be refreshed. Reload this page and try again.' };
        }
        if (error.status === 422 || error.code === 'VALIDATION_ERROR') {
            return { text: error.message };
        }
        if (error.code === 'AI_NOT_CONFIGURED') {
            return { text: 'The educational assistant is not configured right now.' };
        }
        if (error.code === 'AI_UNAVAILABLE' || error.status >= 500) {
            return { text: 'The educational assistant is temporarily unavailable. Please try again later.' };
        }
        return { text: 'Could not reach the assistant. Check your connection and try again.' };
    }

    async function submitQuestion(question) {
        const cleaned = question.trim();
        if (!cleaned || cleaned.length > 600 || sendButton.disabled) return;
        errorBox.hidden = true;
        emptyState.hidden = true;
        appendMessage('user', cleaned);
        input.value = '';
        input.disabled = true;
        sendButton.disabled = true;
        loading.hidden = false;
        const pending = appendMessage('assistant', 'Searching reviewed educational sources…');
        pending.parentElement.setAttribute('aria-busy', 'true');
        try {
            const token = await getCsrfToken();
            const result = await ask(cleaned, token);
            pending.parentElement.remove();
            renderAnswer(result);
        } catch (error) {
            pending.parentElement.remove();
            const state = messageForError(error);
            showError(state.text, state.login);
        } finally {
            input.disabled = false;
            sendButton.disabled = false;
            loading.hidden = true;
            input.focus();
        }
    }

    form.addEventListener('submit', (event) => {
        event.preventDefault();
        submitQuestion(input.value);
    });
    document.querySelectorAll('.suggestion-chip').forEach((button) => {
        button.addEventListener('click', () => submitQuestion(button.textContent));
    });
})();
