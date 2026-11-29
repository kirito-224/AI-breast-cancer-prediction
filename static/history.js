(() => {
    const list = document.getElementById('history-list');
    if (!list) return;

    const filter = document.getElementById('diagnosis-filter');
    const loading = document.getElementById('history-loading');
    const errorBox = document.getElementById('history-error');
    const empty = document.getElementById('history-empty');
    const noFilterResults = document.getElementById('history-no-filter-results');
    const pagination = document.getElementById('history-pagination');
    const previousButton = document.getElementById('history-previous');
    const nextButton = document.getElementById('history-next');
    const pageLabel = document.getElementById('history-page-label');
    const countLabel = document.getElementById('history-count');
    let page = 1;
    let pageCount = 0;
    let requestNumber = 0;

    function showError(message, needsLogin = false) {
        errorBox.replaceChildren();
        errorBox.hidden = false;
        errorBox.append(document.createTextNode(message));
        if (needsLogin) {
            errorBox.append(document.createTextNode(' '));
            const link = document.createElement('a');
            link.href = '/login?next=%2Fhistory';
            link.textContent = 'Sign in again';
            errorBox.append(link);
        }
    }

    function displayDate(value) {
        if (typeof value !== 'string') return 'Date unavailable';
        const parsed = new Date(value.replace(' ', 'T'));
        return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
    }

    async function requestJson(url) {
        const response = await fetch(url, { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
        let payload;
        try { payload = await response.json(); } catch (_) { payload = null; }
        if (!response.ok || !payload || payload.success !== true) {
            const error = new Error(payload?.error?.message || 'The request could not be completed.');
            error.code = payload?.error?.code || '';
            error.status = response.status;
            throw error;
        }
        return payload.data;
    }

    function setDetailText(node, label, value) {
        const wrapper = document.createElement('div');
        const heading = document.createElement('strong');
        heading.textContent = label;
        const text = document.createElement('span');
        text.textContent = value;
        wrapper.append(heading, text);
        node.append(wrapper);
    }

    function createRecord(record) {
        const details = document.createElement('details');
        details.className = 'history-record';
        const summary = document.createElement('summary');

        const identifier = document.createElement('span');
        identifier.className = 'record-number';
        identifier.textContent = `Prediction #${record.prediction_id}`;

        const date = document.createElement('time');
        date.className = 'record-date';
        date.dateTime = record.created_at || '';
        date.textContent = displayDate(record.created_at);

        const diagnosis = document.createElement('span');
        const malignant = record.diagnosis === 'M';
        diagnosis.className = `diagnosis-badge ${malignant ? 'malignant' : 'benign'}`;
        diagnosis.textContent = malignant ? 'Malignant (M)' : 'Benign (B)';

        const confidence = document.createElement('span');
        confidence.className = 'record-confidence';
        confidence.textContent = `${Number(record.confidence).toFixed(2)}% confidence`;
        summary.append(identifier, diagnosis, date, confidence);

        const detail = document.createElement('div');
        detail.className = 'record-detail';
        detail.setAttribute('aria-live', 'polite');
        const loadingLabel = document.createElement('span');
        loadingLabel.className = 'detail-loading';
        loadingLabel.textContent = 'Open a record to load its saved summary.';
        detail.append(loadingLabel);

        let loaded = false;
        details.addEventListener('toggle', async () => {
            if (!details.open || loaded) return;
            detail.replaceChildren();
            loadingLabel.textContent = 'Loading saved prediction details…';
            detail.append(loadingLabel);
            try {
                const result = await requestJson(`/api/v1/predictions/${encodeURIComponent(record.prediction_id)}`);
                detail.replaceChildren();
                setDetailText(detail, 'Diagnosis', result.diagnosis === 'M' ? 'Malignant (M)' : 'Benign (B)');
                setDetailText(detail, 'Model confidence', `${Number(result.confidence).toFixed(2)}%`);
                setDetailText(detail, 'Prediction date', displayDate(result.created_at));
                if (result.model_version) setDetailText(detail, 'Model version', result.model_version);
                loaded = true;
            } catch (error) {
                detail.replaceChildren();
                const message = document.createElement('span');
                message.className = 'detail-loading';
                message.textContent = error.status === 401
                    ? 'Your sign-in session has ended. Reload this page after signing in.'
                    : (error.status === 404 ? 'This prediction is not available to this account.' : 'Could not load this prediction. Close and reopen to retry.');
                detail.append(message);
            }
        });

        details.append(summary, detail);
        return details;
    }

    async function loadHistory() {
        const thisRequest = ++requestNumber;
        loading.hidden = false;
        errorBox.hidden = true;
        empty.hidden = true;
        noFilterResults.hidden = true;
        pagination.hidden = true;
        countLabel.textContent = 'Loading your records…';
        list.replaceChildren();

        const parameters = new URLSearchParams({ page: String(page), per_page: '20' });
        if (filter.value) parameters.set('diagnosis', filter.value);
        try {
            const data = await requestJson(`/api/v1/predictions?${parameters.toString()}`);
            if (thisRequest !== requestNumber) return;
            const records = Array.isArray(data.items) ? data.items : [];
            countLabel.textContent = `${data.total} ${data.total === 1 ? 'prediction' : 'predictions'}`;
            if (records.length) {
                records.forEach((record) => list.append(createRecord(record)));
                pageCount = data.pages;
                page = data.page;
                pageLabel.textContent = `Page ${page} of ${pageCount}`;
                previousButton.disabled = page <= 1;
                nextButton.disabled = page >= pageCount;
                pagination.hidden = pageCount <= 1;
            } else if (!filter.value && data.total === 0) {
                empty.hidden = false;
                pageCount = 0;
            } else {
                noFilterResults.hidden = false;
                pageCount = data.pages;
            }
        } catch (error) {
            if (thisRequest !== requestNumber) return;
            countLabel.textContent = 'History could not be loaded';
            if (error.status === 401 || error.code === 'UNAUTHENTICATED') {
                showError('Your sign-in session has ended.', true);
            } else if (error.status === 400) {
                showError('The history request was invalid. Reset the filter and try again.');
            } else {
                showError('Could not load prediction history. Check your connection and try again.');
            }
        } finally {
            if (thisRequest === requestNumber) loading.hidden = true;
        }
    }

    filter.addEventListener('change', () => { page = 1; loadHistory(); });
    previousButton.addEventListener('click', () => { if (page > 1) { page -= 1; loadHistory(); } });
    nextButton.addEventListener('click', () => { if (page < pageCount) { page += 1; loadHistory(); } });
    loadHistory();
})();
