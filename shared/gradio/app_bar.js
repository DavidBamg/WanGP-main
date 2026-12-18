(function () {
    if (window.WanGPAppBar) return;
    const root = () => window.gradioApp ? window.gradioApp() : document;
    const host = () => root().querySelector('#wangp-app-bar');
    const nativeTabs = () => root().querySelector('.wangp-native-app-tabs');
    const basePath = window.WanGPAppLaunch?.base || new URL(window.gradio_config?.root || '/', location.href).pathname.replace(/\/?$/, '/');
    const catalogKey = 'wangp.appDiscovery.catalog:' + (window.WanGPAppLaunch?.base || new URL(window.gradio_config?.root || '/', location.href).pathname.replace(/\/?$/, '/'));
    const sidebarOrderKey = 'wangp.sidebarOrder:' + (window.WanGPAppLaunch?.base || new URL(window.gradio_config?.root || '/', location.href).pathname.replace(/\/?$/, '/'));
    let current = 'plugin_library', opener, runtimeMetrics = null, runtimeSnapshot = null;
    let pendingLibraryPick = false;
    let librarySelectionMode = false;
    let runtimeStatusRequested = false;
    let librarySearchMobile = null;
    let draggedEntry = null, orderBeforeDrag = '';
    let lastCssText = '', cssLoadWarningShown = false, autoHiddenDismissed = false, autoHiddenBand = null;
    let libraryObserver = null;
    let libraryToastObserver = null, libraryToastTimer = null;
    let themeSwitchFrame = 0;
    function storageGet(key) {
        try { return localStorage.getItem(key); } catch (_) { return null; }
    }
    function storageSet(key, value) {
        try { localStorage.setItem(key, value); } catch (_) {}
    }
    function send(id, data) {
        const input = root().querySelector('#' + id + ' textarea, #' + id + ' input');
        if (!input) return; // A window focus can arrive before Gradio mounts the controls.
        input.value = JSON.stringify({...data, nonce: Date.now() + Math.random()});
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.dispatchEvent(new Event('change', {bubbles: true}));
    }
    function closeMenu() {
        const menu = host()?.querySelector('.app-bar-menu');
        if (menu) menu.hidden = true;
        host()?.querySelector('.app-bar-more')?.setAttribute('aria-expanded', 'false');
    }
    function closeIntro() {
        const backdrop = host()?.querySelector('.app-welcome-backdrop');
        if (backdrop) backdrop.hidden = true;
        opener?.focus({preventScroll: true});
    }
    function intro(plugin, button, onboarding = true) {
        closeMenu();
        opener = button;
        const backdrop = host().querySelector('.app-welcome-backdrop');
        const card = backdrop.querySelector(`[data-app-intro="${CSS.escape(plugin)}"]`);
        if (!card) return;
        backdrop.querySelectorAll('[data-app-intro]').forEach(card => card.hidden = card.dataset.appIntro !== plugin);
        card.querySelectorAll('[data-app-onboarding]').forEach(section => section.hidden = !onboarding);
        card.querySelector('[data-app-information]').hidden = onboarding;
        backdrop.hidden = false;
        card.querySelector(onboarding ? '[data-app-decision="keep"]' : '[data-app-close]').focus();
    }
    function layout() {
        const shell = host();
        if (!shell) return;
        initializeControls(shell);
        updateAutoHidden(shell);
        const viewport = shell.querySelector('.app-bar-viewport');
        if (!viewport) return;
        applySavedSidebarOrder(shell);
        const overflow = shell.querySelector('.app-bar-overflow');
        overflow.hidden = true;
        if (viewport.scrollWidth > viewport.clientWidth + 1) overflow.hidden = false;
        viewport.scrollLeft = 0;
        const bounds = viewport.getBoundingClientRect();
        const hiddenTargets = new Set();
        viewport.querySelectorAll('.app-bar-entry').forEach(entry => {
            const button = entry.querySelector('.app-bar-link');
            if (!button) return;
            const rect = entry.getBoundingClientRect();
            const fits = rect.left >= bounds.left - 1 && rect.right <= bounds.right + 1;
            entry.style.visibility = fits ? '' : 'hidden';
            if (!entry.hidden && !button.hidden && !fits) hiddenTargets.add(button.dataset.appRoute);
        });
        shell.querySelectorAll('.app-bar-menu .app-bar-entry').forEach(entry => {
            const button = entry.querySelector('.app-bar-link');
            entry.hidden = !button || !hiddenTargets.has(button.dataset.appRoute);
        });
        const more = shell.querySelector('.app-bar-more');
        if (hiddenTargets.has(current)) more.setAttribute('aria-current', 'page');
        else more.removeAttribute('aria-current');
    }
    function updateAutoHidden(shell) {
        const width = window.innerWidth;
        const band = width <= 560 ? 'small' : width <= 900 ? 'compact' : 'full';
        if (band !== autoHiddenBand) {
            autoHiddenBand = band;
            autoHiddenDismissed = false;
        }
        const shouldAutoHide = band !== 'full';
        const autoHidden = shouldAutoHide && !autoHiddenDismissed;
        document.documentElement.classList.toggle(
            'wangp-sidebar-auto-hidden',
            autoHidden
        );
        if (autoHidden) {
            const button = shell.querySelector('.app-bar-collapse');
            button?.setAttribute('aria-label', 'Expand sidebar');
            if (button) button.title = 'Expand sidebar';
        }
    }
    function initializeControls(shell) {
        if (shell.dataset.controlsReady === 'true') return;
        shell.dataset.controlsReady = 'true';
        const collapsed = storageGet('wangp.sidebarCollapsed') === 'true';
        setCollapsed(shell, collapsed, false);
        const savedTheme = storageGet('wangp.colorMode');
        const dark = savedTheme ? savedTheme === 'dark' : document.documentElement.classList.contains('dark') || document.body.classList.contains('dark');
        setTheme(shell, dark, false);
    }
    function setCollapsed(shell, collapsed, save = true) {
        shell.classList.toggle('is-collapsed', collapsed);
        document.documentElement.classList.toggle('wangp-sidebar-collapsed', collapsed);
        const button = shell.querySelector('.app-bar-collapse');
        if (button) {
            const label = collapsed ? 'Expand sidebar' : 'Collapse sidebar';
            button.setAttribute('aria-label', label);
            button.title = label;
        }
        if (save) storageSet('wangp.sidebarCollapsed', String(collapsed));
    }
    function closeCompactSidebar() {
        const shell = host();
        if (!shell || window.innerWidth > 900) return;
        autoHiddenDismissed = false;
        document.documentElement.classList.add('wangp-sidebar-auto-hidden');
        setCollapsed(shell, true);
        layout();
    }
    function setTheme(shell, dark, save = true) {
        const page = document.documentElement;
        const changed = page.classList.contains('dark') !== dark || document.body.classList.contains('dark') !== dark;
        if (changed) {
            page.classList.add('wangp-theme-switching');
            if (themeSwitchFrame) cancelAnimationFrame(themeSwitchFrame);
        }
        page.classList.toggle('dark', dark);
        document.body.classList.toggle('dark', dark);
        if (changed) {
            themeSwitchFrame = requestAnimationFrame(() => {
                themeSwitchFrame = requestAnimationFrame(() => {
                    page.classList.remove('wangp-theme-switching');
                    themeSwitchFrame = 0;
                });
            });
        }
        const button = shell.querySelector('[data-theme-toggle]');
        if (button) {
            button.classList.toggle('is-dark', dark);
            button.title = dark ? 'Switch to light mode' : 'Switch to dark mode';
            button.setAttribute('aria-label', button.title);
        }
        if (save) storageSet('wangp.colorMode', dark ? 'dark' : 'light');
    }
    function formatDuration(seconds, clock = false) {
        seconds = Math.max(0, Math.floor(Number(seconds) || 0));
        if (clock) {
            const hours = Math.floor(seconds / 3600);
            return `${String(hours).padStart(2, '0')}h${String(Math.floor(seconds % 3600 / 60)).padStart(2, '0')}m${String(seconds % 60).padStart(2, '0')}s`;
        }
        if (seconds >= 365 * 86400) return `${Math.floor(seconds / (365 * 86400))}y`;
        if (seconds >= 30 * 86400) return `${Math.floor(seconds / (30 * 86400))}m`;
        if (seconds >= 7 * 86400) return `${Math.floor(seconds / (7 * 86400))}w`;
        if (seconds >= 86400) return `${Math.floor(seconds / 86400)}d`;
        const hours = Math.floor(seconds / 3600);
        const minutes = Math.floor(seconds % 3600 / 60);
        const rest = seconds % 60;
        if (hours) return `${hours}h${minutes}m${rest}s`;
        if (minutes) return `${minutes}m${rest}s`;
        return `${rest}s`;
    }
    function renderRuntimeDetails(data) {
        const panel = host()?.querySelector('[data-runtime-panel]');
        const skeleton = panel?.querySelector('[data-runtime-skeleton]');
        const details = panel?.querySelector('[data-runtime-details]');
        if (!panel || !skeleton || !details) return;
        if (!data.metrics) {
            skeleton.hidden = false;
            details.hidden = true;
            return;
        }
        skeleton.hidden = true;
        details.hidden = false;
        const existingModel = details.querySelector('.wangp-runtime-model');
        if (existingModel) {
            existingModel.textContent = data.model || 'No model loaded';
            const dot = details.querySelector('.wangp-runtime-dot');
            dot.className = `wangp-runtime-dot is-${data.status || 'idle'}`;
            dot.setAttribute('aria-label', data.status || 'idle');
            details.querySelector('.wangp-runtime-current').textContent = `Current Generation: ${formatDuration(data.active ? data.elapsed : 0, true)}`;
            details.querySelector('.wangp-runtime-previous').textContent = `Previous Generation: ${formatDuration(data.previousElapsed || 0, true)}`;
            const stop = details.querySelector('[data-runtime-stop]');
            stop.disabled = !data.active;
            stop.title = data.active ? 'Stop the current generation' : 'No generation is running';
            const metrics = details.querySelectorAll('.wangp-runtime-metrics span');
            for (const [index, [label, key]] of [['Disk', 'disk'], ['RAM', 'ram'], ['CPU', 'cpu'], ['GPU', 'gpu']].entries()) {
                metrics[index].textContent = `${label}: ${data.metrics[key] || 'Unavailable'}`;
            }
            return;
        }
        details.replaceChildren();
        const add = (tag, className, text) => {
            const node = document.createElement(tag);
            if (className) node.className = className;
            if (text !== undefined) node.textContent = text;
            details.append(node);
            return node;
        };
        add('h3', 'wangp-runtime-model', data.model || 'No model loaded');
        const sessionCard = add('section', 'wangp-runtime-card wangp-runtime-session-card');
        const session = document.createElement('div');
        session.className = 'wangp-runtime-session';
        const dot = document.createElement('span');
        dot.className = `wangp-runtime-dot is-${data.status || 'idle'}`;
        dot.setAttribute('aria-label', data.status || 'idle');
        session.append(dot);
        const sessionTitle = document.createElement('u');
        sessionTitle.textContent = 'Session Duration';
        session.append(sessionTitle);
        sessionCard.append(session);
        const current = add('p', 'wangp-runtime-current', `Current Generation: ${formatDuration(data.active ? data.elapsed : 0, true)}`);
        const previous = add('p', 'wangp-runtime-previous', `Previous Generation: ${formatDuration(data.previousElapsed || 0, true)}`);
        const stop = add('button', 'wangp-runtime-stop', 'Stop Generation');
        stop.type = 'button';
        stop.dataset.runtimeStop = '';
        stop.disabled = !data.active;
        stop.title = data.active ? 'Stop the current generation' : 'No generation is running';
        sessionCard.append(current, previous);
        sessionCard.append(stop);
        const metricsCard = add('section', 'wangp-runtime-card wangp-runtime-metrics-card');
        const metrics = document.createElement('div');
        metrics.className = 'wangp-runtime-metrics';
        for (const [label, key] of [['Disk', 'disk'], ['RAM', 'ram'], ['CPU', 'cpu'], ['GPU', 'gpu']]) {
            const row = document.createElement('span');
            row.textContent = `${label}: ${data.metrics[key] || 'Unavailable'}`;
            metrics.append(row);
        }
        metricsCard.append(metrics);
    }
    function runtime(value) {
        let data;
        try { data = JSON.parse(value || '{}'); } catch (_) { return; }
        const shell = host();
        if (!shell || typeof data !== 'object' || data === null) return;
        if (data.metrics) runtimeMetrics = data.metrics;
        else if (runtimeMetrics) data.metrics = runtimeMetrics;
        runtimeSnapshot = {...data, receivedAt: Date.now()};
        const indicator = shell.querySelector('[data-runtime-toggle]');
        if (indicator && data.status) {
            indicator.classList.remove('is-running', 'is-stopped', 'is-idle');
            indicator.classList.add(`is-${data.status}`);
            indicator.querySelector('[data-runtime-duration]').textContent = formatDuration(data.elapsed);
            indicator.setAttribute('aria-label', `Generation status: ${data.status}, ${formatDuration(data.elapsed)}`);
        }
        const temporary = shell.querySelector('[data-temporary-toggle]');
        if (temporary && typeof data.temporary === 'boolean') {
            temporary.classList.toggle('is-active', data.temporary);
            temporary.setAttribute('aria-pressed', String(data.temporary));
            temporary.setAttribute('aria-label', data.temporary ? 'Disable Temporary Mode' : 'Enable Temporary Mode');
            temporary.title = data.temporary ? 'Temporary Mode is on' : 'Temporary Mode is off';
        }
        if (!shell.querySelector('[data-runtime-panel]')?.hidden) renderRuntimeDetails(data);
    }
    function tickRuntime() {
        if (!runtimeSnapshot) return;
        const data = {...runtimeSnapshot};
        if (data.active) data.elapsed += Math.floor((Date.now() - data.receivedAt) / 1000);
        const shell = host();
        const indicator = shell?.querySelector('[data-runtime-toggle]');
        if (indicator) indicator.querySelector('[data-runtime-duration]').textContent = formatDuration(data.elapsed);
        if (shell && !shell.querySelector('[data-runtime-panel]')?.hidden) renderRuntimeDetails(data);
    }
    function syncHeaderPopoverState(shell = host()) {
        if (!shell) return;
        for (const [toggleSelector, panelSelector] of [
            ['[data-library-filter-toggle]', '[data-library-filter]'],
            ['[data-library-info-toggle]', '[data-library-info]'],
            ['[data-runtime-toggle]', '[data-runtime-panel]']
        ]) {
            const panel = shell.querySelector(panelSelector);
            shell.querySelector(toggleSelector)?.setAttribute('aria-expanded', String(Boolean(panel && !panel.hidden)));
        }
    }
    function closeSmallHeaderPopovers(except) {
        if (window.innerWidth > 600) return;
        const shell = host();
        if (!shell) return;
        shell.querySelectorAll('[data-library-filter], [data-library-info], [data-runtime-panel]').forEach(panel => {
            if (panel !== except) panel.hidden = true;
        });
        syncHeaderPopoverState(shell);
    }
    function toggleRuntimePanel() {
        const shell = host();
        const panel = shell?.querySelector('[data-runtime-panel]');
        if (!panel) return;
        if (panel.hidden) closeSmallHeaderPopovers(panel);
        panel.hidden = !panel.hidden;
        syncHeaderPopoverState(shell);
        if (!panel.hidden) {
            runtimeMetrics = null;
            if (runtimeSnapshot) {
                runtimeSnapshot = {...runtimeSnapshot};
                delete runtimeSnapshot.metrics;
            }
            renderRuntimeDetails({});
            setTimeout(() => send('wangp_runtime_request', {metrics: true}), 80);
        }
    }
    async function refreshLiveStylesheet() {
        const style = root().querySelector('#wangp-app-bar-styles');
        const path = window.WanGPAppBarCssPath;
        if (!style || !path || document.hidden) return;
        const url = new URL(basePath + 'gradio_api/file=' + encodeURIComponent(path), location.href);
        url.searchParams.set('wangp_live', String(Date.now()));
        try {
            const response = await fetch(url, {cache: 'no-store', credentials: 'same-origin'});
            if (!response.ok) throw new Error(`CSS refresh returned HTTP ${response.status}`);
            const css = await response.text();
            if (css !== lastCssText && css !== style.textContent) {
                style.textContent = css;
                lastCssText = css;
                requestAnimationFrame(layout);
            } else if (!lastCssText) {
                lastCssText = css;
            }
            cssLoadWarningShown = false;
        } catch (error) {
            if (!cssLoadWarningShown) {
                console.warn('WanGP sidebar live styling is unavailable; the current styling remains active.', error);
                cssLoadWarningShown = true;
            }
        }
    }
    function savedSidebarOrder() {
        try {
            const order = JSON.parse(storageGet(sidebarOrderKey) || '[]');
            return Array.isArray(order) ? order.filter(item => typeof item === 'string') : [];
        } catch (_) {
            return [];
        }
    }
    function applySavedSidebarOrder(shell) {
        const order = savedSidebarOrder();
        if (!order.length) return;
        const rank = new Map(order.map((route, index) => [route, index]));
        shell.querySelectorAll('.app-bar-apps, .app-bar-menu').forEach(list => {
            const entries = Array.from(list.children).filter(entry => entry.matches('.app-bar-entry'));
            const sorted = entries.map((entry, index) => ({entry, index}))
                .sort((a, b) => (rank.get(a.entry.dataset.appEntry) ?? Number.MAX_SAFE_INTEGER)
                    - (rank.get(b.entry.dataset.appEntry) ?? Number.MAX_SAFE_INTEGER) || a.index - b.index)
                .map(item => item.entry);
            if (entries.some((entry, index) => entry !== sorted[index])) list.replaceChildren(...sorted);
        });
    }
    function commitSidebarOrder(list) {
        const entries = Array.from(list.children).filter(entry => entry.matches('.app-bar-entry'));
        const routes = entries.map(entry => entry.dataset.appEntry);
        storageSet(sidebarOrderKey, JSON.stringify(routes));
        const plugins = Array.from(new Set(entries
            .filter(entry => entry.dataset.appPersistPlugin === 'true')
            .map(entry => entry.dataset.appPlugin)
            .filter(Boolean)));
        send('save_action_input', {restart: false, app_bar_order: true, enabled_plugins: plugins});
    }
    function sidebarEntryOrder(list) {
        return Array.from(list.children)
            .filter(entry => entry.matches('.app-bar-entry'))
            .map(entry => entry.dataset.appEntry)
            .join('|');
    }
    function syncSelection(selector, inputId) {
        const ids = Array.from(root().querySelectorAll(selector)).filter(input => input.checked).map(input => input.dataset.librarySelect || input.dataset.trashSelect);
        send(inputId, {ids});
    }
    function syncLibrarySelection() {
        const grid = root().querySelector('#wangp-library-grid');
        if (!grid) return;
        const isPicker = grid.classList.contains('is-picker');
        const isSelecting = grid.classList.contains('is-selecting');
        if (!isPicker && !isSelecting) return;
        const selected = grid.querySelectorAll('[data-library-select]:checked').length;
        const toolbar = grid.querySelector('[data-library-selection-toolbar]');
        if (toolbar) {
            toolbar.hidden = selected === 0;
            const count = toolbar.querySelector('[data-library-selection-count]');
            if (count) count.textContent = `${selected} selected`;
        }
    }
    function gridColumnCount(grid) {
        const tracks = getComputedStyle(grid).gridTemplateColumns;
        let depth = 0, count = 0, inTrack = false;
        for (const character of tracks) {
            if (character === '(') depth++;
            else if (character === ')') depth--;
            if (/\s/.test(character) && depth === 0) {
                if (inTrack) count++;
                inTrack = false;
            } else inTrack = true;
        }
        return count + Number(inTrack);
    }
    function layoutLibraryCards() {
        const previews = root().querySelectorAll('#wangp-library-content .wangp-library-preview[data-kind="image"], #wangp-library-content .wangp-library-preview[data-kind="video"]');
        previews.forEach(preview => {
            const media = preview.querySelector('img, video');
            if (!media) return;
            const update = () => {
                const width = media instanceof HTMLVideoElement ? media.videoWidth : media.naturalWidth;
                const height = media instanceof HTMLVideoElement ? media.videoHeight : media.naturalHeight;
                if (!width || !height) return;
                const ratio = width / height;
                preview.style.aspectRatio = `${width} / ${height}`;
                const grid = preview.closest('.wangp-library-grid');
                const columns = grid ? gridColumnCount(grid) : 1;
                preview.closest('.wangp-library-card')?.classList.toggle('is-wide', columns > 1 && ratio >= 1.45);
            };
            if (media instanceof HTMLVideoElement) {
                if (media.videoWidth && media.videoHeight) update();
                else if (media.dataset.wangpAspectBound !== 'true') {
                    media.dataset.wangpAspectBound = 'true';
                    media.addEventListener('loadedmetadata', update, {once: true});
                }
            } else if (media.complete) {
                update();
            } else if (media.dataset.wangpAspectBound !== 'true') {
                media.dataset.wangpAspectBound = 'true';
                media.addEventListener('load', update, {once: true});
            }
        });
    }
    function filterLibrary() {
        const shell = host();
        const query = shell?.querySelector('[data-library-search]')?.value.trim().toLocaleLowerCase() || '';
        const filter = shell?.querySelector('[data-library-filter]');
        const kinds = new Set(Array.from(filter?.querySelectorAll('[data-filter-kind]:checked') || []).map(input => input.value));
        const mediaKinds = new Set(Array.from(kinds).filter(kind => kind !== 'collection'));
        const assets = new Set(Array.from(filter?.querySelectorAll('[data-filter-asset]:checked') || []).map(input => input.value));
        const resolutions = new Set(Array.from(filter?.querySelectorAll('[data-filter-resolution]:checked') || []).map(input => input.value));
        const cards = Array.from(root().querySelectorAll('#wangp-library-content .wangp-library-card'));
        const collectionSection = root().querySelector('#wangp-library-content [data-library-collection-section]');
        const collectionCards = Array.from(collectionSection?.querySelectorAll('[data-library-collection-card]') || []);
        const grid = root().querySelector('#wangp-library-content .wangp-library-grid');
        const oldest = filter?.querySelector('[name="wangp-library-sort"]:checked')?.value === 'oldest';
        const sorted = [...cards].sort((a, b) => {
            const favorite = Number(b.dataset.favorite === 'true') - Number(a.dataset.favorite === 'true');
            if (favorite) return favorite;
            const difference = Number(a.dataset.modified || 0) - Number(b.dataset.modified || 0);
            return (oldest ? difference : -difference) || a.textContent.localeCompare(b.textContent);
        });
        if (grid && sorted.some((card, index) => card !== cards[index])) grid.replaceChildren(...sorted);
        let visibleCount = 0;
        sorted.forEach(card => {
            const cardKinds = (card.dataset.kinds || card.dataset.kind || '').split(/\s+/);
            const kindMatches = mediaKinds.size > 0 && cardKinds.some(kind => mediaKinds.has(kind) || (kind === 'world' && mediaKinds.has('3d')));
            const assetTypeSelected = assets.has('uploaded') || assets.has('generated');
            const assetMatches = (!assets.has('favorites') || card.dataset.favorite === 'true')
                && (!assetTypeSelected || assets.has(card.dataset.origin));
            const cardResolution = (card.dataset.resolution || '').split(/\s+/).filter(Boolean);
            const resolutionMatches = cardResolution.length === 0 || !resolutions.size || cardResolution.some(value => resolutions.has(value));
            const textMatches = !query || `${card.textContent} ${card.dataset.kinds || ''} ${card.dataset.origin || ''}`.toLocaleLowerCase().includes(query);
            card.hidden = !(kindMatches && assetMatches && resolutionMatches && textMatches);
            if (!card.hidden) visibleCount++;
        });
        let visibleCollections = 0;
        collectionCards.forEach(card => {
            const matches = !query || card.textContent.toLocaleLowerCase().includes(query);
            card.hidden = !(kinds.has('collection') && matches);
            if (!card.hidden) visibleCollections++;
        });
        if (collectionSection) collectionSection.hidden = visibleCollections === 0;
        visibleCount += visibleCollections;
        const count = shell?.querySelector('[data-library-filter-count]');
        if (count) count.textContent = `${visibleCount} result${visibleCount === 1 ? '' : 's'}`;
        layoutLibraryCards();
        syncLibrarySelection();
    }
    function syncLibraryToast() {
        const status = root().querySelector('#wangp-library-status');
        if (!status) return;
        const hasMessage = Boolean(status.textContent.trim());
        status.classList.toggle('is-visible', hasMessage);
        if (!hasMessage) return;
        clearTimeout(libraryToastTimer);
        libraryToastTimer = setTimeout(() => status.classList.remove('is-visible'), 4200);
    }
    function openLibraryDialog(selector) {
        const dialog = root().querySelector(selector);
        if (!dialog) return;
        dialog.hidden = false;
        requestAnimationFrame(() => dialog.querySelector('input:not([type="color"]), select')?.focus());
    }
    function closeLibraryDialog(dialog) {
        if (dialog) dialog.hidden = true;
    }
    function syncLibraryHeader() {
        const tools = host()?.querySelector('[data-library-header-tools]');
        const shell = host();
        const isLibrary = current === 'plugin_library';
        if (tools) tools.hidden = !isLibrary;
        const searchField = shell?.querySelector('.wangp-library-search');
        if (searchField) {
            const mobile = window.innerWidth <= 600;
            if (librarySearchMobile !== mobile) {
                searchField.classList.toggle('is-collapsed', mobile);
                librarySearchMobile = mobile;
            }
            const toggle = searchField.querySelector('[data-library-search-toggle]');
            const collapsed = searchField.classList.contains('is-collapsed');
            toggle?.setAttribute('aria-label', collapsed ? 'Expand Library search' : 'Collapse Library search');
            if (toggle) toggle.title = collapsed ? 'Expand Library search' : 'Collapse Library search';
        }
        const upload = shell?.querySelector('[data-library-upload]')?.closest('.wangp-library-header-action');
        const info = shell?.querySelector('[data-library-info-toggle]')?.closest('.wangp-library-header-action');
        if (upload) upload.hidden = !isLibrary;
        if (info) info.hidden = !isLibrary;
        if (current === 'plugin_library' && !libraryObserver) {
            const content = root().querySelector('#wangp-library-content');
            if (content) {
                libraryObserver = new MutationObserver(() => {
                    filterLibrary();
                    syncLibraryToast();
                });
                libraryObserver.observe(content, {childList: true, subtree: true});
            }
        }
        if (!libraryToastObserver) {
            const status = root().querySelector('#wangp-library-status');
            if (status) {
                libraryToastObserver = new MutationObserver(syncLibraryToast);
                libraryToastObserver.observe(status, {childList: true, characterData: true, subtree: true});
            }
        }
        syncLibraryToast();
        filterLibrary();
    }
    function sync() {
        const shell = host(), native = nativeTabs();
        if (!shell?.querySelector('.app-bar')) return;
        const active = native?.querySelector(':scope > .tab-wrapper button[data-tab-id][aria-selected="true"]');
        if (!active) { layout(); return; }
        native.querySelector(':scope > .tab-wrapper').setAttribute('aria-hidden', 'true');
        current = active.dataset.tabId;
        document.documentElement.classList.toggle('wangp-library-tab', current === 'plugin_library');
        document.documentElement.classList.toggle('wangp-main-tab', current === 'media_gen');
        if (JSON.parse(shell.querySelector('.app-bar').dataset.removedApps).includes(current)) {
            activate('media_gen');
            return;
        }
        const highlighted = current === 'plugin_model_manager' ? 'plugin_configuration' : current;
        shell.querySelectorAll('[data-app-route]').forEach(button => {
            const target = button.dataset.appRoute;
            button.hidden = !native.querySelector(`:scope > .tab-wrapper button[data-tab-id="${CSS.escape(target)}"]`);
            const entry = button.closest('.app-bar-entry');
            if (entry && button.classList.contains('app-bar-link')) entry.hidden = button.hidden;
            if (button.classList.contains('app-bar-link') && target === highlighted) button.setAttribute('aria-current', 'page');
            else if (button.classList.contains('app-bar-link')) button.removeAttribute('aria-current');
        });
        layout();
        syncLibraryHeader();
    }
    function activate(target) {
        closeMenu();
        const button = nativeTabs().querySelector(`:scope > .tab-wrapper button[data-tab-id="${CSS.escape(target)}"]`);
        if (button?.getAttribute('aria-selected') === 'true') window.WanGPAddonNavigation?.selected(target);
        else button?.click();
    }
    window.WanGPAppBar = {
        introduce(target) {
            const link = host().querySelector(`[data-app-route="${CSS.escape(target)}"]`);
            if (link) intro(link.dataset.appPlugin, link);
        },
        navigate(target, initial = false) { send('wangp_app_route', {target, initial}); },
        commitRoute(value) {
            const {target, initial} = JSON.parse(value);
            window.WanGPAddonNavigation?.beforeRoute(target);
            const link = host().querySelector(`[data-app-route="${CSS.escape(target)}"]`);
            if (!initial && link?.dataset.appIntroPending === 'true') intro(link.dataset.appPlugin, link);
            else activate(target);
            if (pendingLibraryPick) {
                pendingLibraryPick = false;
                if (target === 'plugin_library') send('wangp_library_action', {action: 'toggle_selection'});
            }
        },
        selected(target) {
            current = target;
            closeMenu();
            const link = host()?.querySelector(`[data-app-route="${CSS.escape(target)}"]`);
            if (link?.dataset.appIntroPending === 'true') intro(link.dataset.appPlugin, link);
            window.WanGPAddonNavigation?.selected(target);
            requestAnimationFrame(sync);
            syncLibraryHeader();
        },
        refresh() {
            requestAnimationFrame(() => {
                sync();
                window.WanGPAddonNavigation?.refresh();
                syncLibraryHeader();
                if (!runtimeStatusRequested) {
                    runtimeStatusRequested = true;
                    send('wangp_runtime_request', {});
                }
                if (!window.WanGPAppBarRuntimeTimer) {
                    window.WanGPAppBarRuntimeTimer = setInterval(tickRuntime, 1000);
                }
            });
        },
        order(plugins) {
            // Links of these Plugins take their places in this order; the other links stay where they are.
            const rank = link => plugins.indexOf(link.dataset.appPlugin);
            host()?.querySelectorAll('.app-bar-apps, .app-bar-menu').forEach(list => {
                const links = [...list.children], moved = links.filter(link => rank(link) >= 0).sort((a, b) => rank(a) - rank(b));
                list.replaceChildren(...links.map(link => rank(link) >= 0 ? moved.shift() : link));
            });
            layout();
        },
        visited(value) {
            const visited = JSON.parse(value);
            host()?.querySelectorAll('[data-app-plugin]').forEach(button => {
                if (visited.includes(button.dataset.appPlugin)) {
                    const badge = button.querySelector('.app-bar-new');
                    badge?.classList.add('is-seen');
                    badge?.setAttribute('aria-hidden', 'true');
                    button.dataset.appIntroPending = 'false';
                }
            });
            requestAnimationFrame(sync);
            try { localStorage.setItem(catalogKey, String(Date.now())); } catch (_) { /* The next page focus refreshes shared state. */ }
        },
        changed() {
            closeIntro();
            requestAnimationFrame(sync);
            try { localStorage.setItem(catalogKey, String(Date.now())); } catch (_) { /* The next page focus refreshes shared state. */ }
        },
        reviewed(value) {
            const {plugin, action} = JSON.parse(value);
            closeIntro();
            if (action === 'keep') {
                const link = host().querySelector(`[data-app-plugin="${CSS.escape(plugin)}"]`);
                if (link) {
                    host().querySelectorAll(`[data-app-plugin="${CSS.escape(plugin)}"]`).forEach(button => button.dataset.appIntroPending = 'false');
                    activate(link.dataset.appRoute);
                }
            } else activate('media_gen');
            this.changed();
        },
        runtime
    };
    document.addEventListener('click', event => {
        const button = event.target.closest('button');
        const createDialog = event.target.closest('[data-library-create-dialog]');
        const addDialog = event.target.closest('[data-library-add-dialog]');
        if (event.target === createDialog || event.target === addDialog) {
            closeLibraryDialog(event.target);
            return;
        }
        if (button?.hasAttribute('data-library-dialog-close')) {
            closeLibraryDialog(button.closest('[data-library-create-dialog], [data-library-add-dialog]'));
            return;
        }
        if (button?.hasAttribute('data-library-selection-create-open')) {
            openLibraryDialog('[data-library-create-dialog]');
            return;
        }
        if (button?.hasAttribute('data-library-selection-add-open')) {
            openLibraryDialog('[data-library-add-dialog]');
            return;
        }
        if (button?.hasAttribute('data-library-selection-cancel')) {
            send('wangp_library_action', {action: 'cancel_selection'});
            return;
        }
        if (button?.hasAttribute('data-library-collection-open')) {
            send('wangp_library_action', {action: 'collection_open', id: button.dataset.libraryCollectionOpen});
            return;
        }
        if (button?.hasAttribute('data-library-collection-back')) {
            send('wangp_library_action', {action: 'collection_back'});
            return;
        }
        if (button?.hasAttribute('data-library-upload') || button?.hasAttribute('data-library-upload-empty')) {
            const upload = root().querySelector('#wangp-library-upload');
            const input = upload?.querySelector('input[type="file"]');
            const trigger = upload?.matches('button') ? upload : upload?.querySelector('button');
            if (input) input.click();
            else trigger?.click();
            return;
        }
        if (button?.hasAttribute('data-library-filter-toggle')) {
            const filter = host()?.querySelector('[data-library-filter]');
            if (filter) {
                if (filter.hidden) closeSmallHeaderPopovers(filter);
                filter.hidden = !filter.hidden;
                syncHeaderPopoverState();
            }
            return;
        }
        if (button?.hasAttribute('data-library-info-toggle')) {
            const info = host()?.querySelector('[data-library-info]');
            if (info) {
                if (info.hidden) closeSmallHeaderPopovers(info);
                info.hidden = !info.hidden;
                syncHeaderPopoverState();
            }
            return;
        }
        if (button?.hasAttribute('data-library-popover-close')) {
            const info = button.closest('[data-library-info]');
            if (info) {
                info.hidden = true;
                syncHeaderPopoverState();
            }
            return;
        }
        if (button?.hasAttribute('data-library-search-toggle')) {
            const field = button.closest('.wangp-library-search');
            const collapsed = field?.classList.toggle('is-collapsed');
            button.setAttribute('aria-label', collapsed ? 'Expand Library search' : 'Collapse Library search');
            button.title = collapsed ? 'Expand Library search' : 'Collapse Library search';
            if (!collapsed) field?.querySelector('[data-library-search]')?.focus();
            return;
        }
        if (button?.hasAttribute('data-library-search-clear')) {
            const field = button.closest('.wangp-library-search');
            const search = field?.querySelector('[data-library-search]');
            if (search) {
                search.value = '';
                filterLibrary();
                if (window.innerWidth <= 600) {
                    field.classList.add('is-collapsed');
                    const toggle = field.querySelector('[data-library-search-toggle]');
                    toggle?.setAttribute('aria-label', 'Expand Library search');
                    if (toggle) toggle.title = 'Expand Library search';
                } else {
                    search.focus();
                }
            }
            return;
        }
        if (button?.dataset.appInfo) { intro(button.dataset.appInfo, button, false); return; }
        if (button?.hasAttribute('data-app-reload')) { location.assign(basePath); return; }
        if (button?.classList.contains('app-bar-collapse')) {
            if (document.documentElement.classList.contains('wangp-sidebar-auto-hidden')) {
                autoHiddenDismissed = true;
                document.documentElement.classList.remove('wangp-sidebar-auto-hidden');
                setCollapsed(host(), false);
                layout();
                return;
            }
            setCollapsed(host(), !host().classList.contains('is-collapsed'));
            layout();
            host()?.addEventListener('transitionend', event => {
                if (event.propertyName === 'width') layout();
            }, {once: true});
            return;
        }
        if (button?.hasAttribute('data-runtime-toggle')) {
            toggleRuntimePanel();
            return;
        }
        if (button?.hasAttribute('data-temporary-toggle')) {
            send('wangp_temporary_mode_request', {enabled: !button.classList.contains('is-active')});
            return;
        }
        if (button?.hasAttribute('data-runtime-stop')) {
            button.disabled = true;
            send('wangp_stop_generation_request', {});
            return;
        }
        if (button?.hasAttribute('data-theme-toggle')) {
            setTheme(host(), !document.documentElement.classList.contains('dark'));
            return;
        }
        if (button?.hasAttribute('data-library-selection-toggle')) {
            const isLibrary = current === 'plugin_library';
            if (!isLibrary) {
                pendingLibraryPick = true;
                window.WanGPAppBar.navigate(button.dataset.appRoute);
                return;
            }
            librarySelectionMode = !librarySelectionMode;
            button.setAttribute('aria-pressed', String(librarySelectionMode));
            button.title = librarySelectionMode ? 'Exit multi-select mode' : 'Toggle multi-select mode';
            send('wangp_library_action', {action: 'toggle_selection'});
            return;
        }
        if (button?.hasAttribute('data-library-batch')) {
            send('wangp_library_action', {action: 'batch_open', id: button.dataset.libraryBatch});
            return;
        }
        if (button?.hasAttribute('data-library-batch-back')) {
            send('wangp_library_action', {action: 'batch_close'});
            return;
        }
        if (button?.hasAttribute('data-library-menu-toggle')) {
            const card = button.closest('.wangp-library-card');
            const menu = card?.querySelector('.wangp-library-menu');
            if (menu) menu.hidden = !menu.hidden;
            card?.classList.toggle('is-actions-open', menu ? !menu.hidden : false);
            return;
        }
        if (button?.hasAttribute('data-library-download-toggle')) {
            const options = button.parentElement?.querySelector('.wangp-library-download-options');
            if (options) options.hidden = !options.hidden;
            return;
        }
        if (button?.dataset.libraryAction) {
            const card = button.closest('.wangp-library-card');
            if (!card) return;
            const action = button.dataset.libraryAction;
            if (action === 'reuse') {
                send('wangp_library_reuse', {id: card.dataset.reuseId || card.dataset.mediaId});
                window.WanGPAppBar.navigate('media_gen');
                return;
            }
            send('wangp_library_action', {
                action,
                id: card.dataset.mediaId,
                favorite: action === 'favorite' ? button.getAttribute('aria-pressed') !== 'true' : undefined
            });
            return;
        }
        if (button?.dataset.appManagerMode) {
            window.WanGPAppBar.navigate(button.dataset.appRoute);
            send('plugin_action_input', {
                action: button.dataset.appManagerMode === 'enable' ? 'enable_next_local' : 'disable_next_local'
            });
            const headingText = button.dataset.appManagerMode === 'enable' ? 'Available Apps & Plugins' : 'Enabled Apps & Plugins';
            setTimeout(() => {
                const heading = Array.from(root().querySelectorAll('h3')).find(item => item.textContent.trim() === headingText);
                heading?.scrollIntoView({behavior: 'smooth', block: 'center'});
            }, 350);
            return;
        }
        const route = button?.dataset.appRoute;
        if (route) { window.WanGPAppBar.navigate(route); return; }
        if (button?.classList.contains('app-bar-more')) {
            const menu = host().querySelector('.app-bar-menu');
            menu.hidden = !menu.hidden;
            button.setAttribute('aria-expanded', String(!menu.hidden));
            if (!menu.hidden) menu.querySelector('button:not([hidden])')?.focus();
            return;
        }
        if (!event.target.closest('.app-bar-overflow')) closeMenu();
        if (button?.classList.contains('app-welcome-close') || button?.hasAttribute('data-app-close') || event.target.classList.contains('app-welcome-backdrop')) closeIntro();
        if (button?.dataset.appDecision) {
            button.disabled = true;
            send('wangp_app_review', {plugin: button.closest('[data-app-intro]').dataset.appIntro, action: button.dataset.appDecision});
        }
        if (button?.dataset.appEnable) {
            button.disabled = true;
            send('plugin_action_input', {action: 'enable_local', plugin_id: button.dataset.appEnable});
        }
        if (button?.dataset.appRemove) send('wangp_app_review', {plugin: button.dataset.appRemove, action: 'remove'});
        if (button?.hasAttribute('data-app-restart')) window.handleRestart();
    });
    document.addEventListener('dragstart', event => {
        const entry = event.target.closest?.('.app-bar-entry[draggable="true"]');
        if (!entry || !entry.closest('.app-bar-apps')) return;
        if (event.target.closest('.app-bar-action')) {
            event.preventDefault();
            return;
        }
        draggedEntry = entry;
        orderBeforeDrag = sidebarEntryOrder(entry.parentElement);
        entry.classList.add('is-dragging');
        if (event.dataTransfer) {
            event.dataTransfer.effectAllowed = 'move';
            event.dataTransfer.setData('text/plain', entry.dataset.appEntry || '');
        }
    });
    document.addEventListener('submit', event => {
        const form = event.target.closest?.('[data-library-create-form], [data-library-add-form]');
        if (!form) return;
        event.preventDefault();
        const ids = Array.from(root().querySelectorAll('#wangp-library-grid.is-picker [data-library-select]:checked'))
            .map(input => input.dataset.librarySelect);
        if (!ids.length) {
            const name = form.querySelector('[data-library-collection-name]');
            if (name) {
                name.setCustomValidity('Select at least one item first.');
                name.reportValidity();
            }
            return;
        }
        if (form.matches('[data-library-create-form]')) {
            const name = form.querySelector('[data-library-collection-name]');
            const color = form.querySelector('[data-library-collection-color]');
            if (!form.reportValidity()) return;
            closeLibraryDialog(form.closest('[data-library-create-dialog]'));
            send('wangp_library_action', {action: 'create_collection', ids, name: name.value.trim(), color: color.value});
        } else {
            const collection = form.querySelector('[data-library-collection-select]');
            if (!form.reportValidity()) return;
            closeLibraryDialog(form.closest('[data-library-add-dialog]'));
            send('wangp_library_action', {action: 'add_to_collection', ids, collection_id: collection.value});
        }
    });
    document.addEventListener('input', event => {
        if (event.target.matches?.('[data-library-collection-name]')) event.target.setCustomValidity('');
    });
    document.addEventListener('dragover', event => {
        if (!draggedEntry) return;
        const list = event.target.closest?.('.app-bar-apps');
        if (!list || list !== draggedEntry.parentElement) return;
        event.preventDefault();
        const target = event.target.closest('.app-bar-entry[draggable="true"]');
        if (!target || target === draggedEntry) return;
        const bounds = target.getBoundingClientRect();
        const after = window.innerWidth <= 760
            ? event.clientX > bounds.left + bounds.width / 2
            : event.clientY > bounds.top + bounds.height / 2;
        list.insertBefore(draggedEntry, after ? target.nextElementSibling : target);
        list.querySelectorAll('.is-drop-target').forEach(item => item.classList.remove('is-drop-target'));
        target.classList.add('is-drop-target');
    });
    document.addEventListener('drop', event => {
        if (draggedEntry && event.target.closest?.('.app-bar-apps')) event.preventDefault();
    });
    document.addEventListener('dragend', () => {
        if (!draggedEntry) return;
        const list = draggedEntry.parentElement;
        draggedEntry.classList.remove('is-dragging');
        list.querySelectorAll('.is-drop-target').forEach(item => item.classList.remove('is-drop-target'));
        if (orderBeforeDrag !== sidebarEntryOrder(list)) commitSidebarOrder(list);
        draggedEntry = null;
        orderBeforeDrag = '';
        layout();
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape') {
            const libraryDialog = root().querySelector('[data-library-create-dialog]:not([hidden]), [data-library-add-dialog]:not([hidden])');
            if (libraryDialog) {
                closeLibraryDialog(libraryDialog);
                return;
            }
            const grid = root().querySelector('#wangp-library-grid');
            if (grid && (grid.classList.contains('is-picker') || grid.classList.contains('is-selecting'))) {
                send('wangp_library_action', {action: 'cancel_selection'});
            }
            const shell = host();
            if (shell) {
                shell.querySelectorAll('[data-library-filter], [data-library-info], [data-runtime-panel]').forEach(panel => panel.hidden = true);
                syncHeaderPopoverState(shell);
            }
        }
        if (!event.altKey || !['ArrowUp', 'ArrowDown'].includes(event.key)) return;
        const entry = event.target.closest?.('.app-bar-entry[draggable="true"]');
        const list = entry?.closest('.app-bar-apps');
        if (!entry || !list) return;
        event.preventDefault();
        if (event.key === 'ArrowUp' && entry.previousElementSibling) list.insertBefore(entry, entry.previousElementSibling);
        if (event.key === 'ArrowDown' && entry.nextElementSibling) list.insertBefore(entry.nextElementSibling, entry);
        commitSidebarOrder(list);
        layout();
    });
    document.addEventListener('pointerdown', event => {
        const grid = root().querySelector('#wangp-library-grid');
        const isPicker = grid?.classList.contains('is-picker');
        const isSelecting = grid?.classList.contains('is-selecting');
        if (!isPicker && !isSelecting) return;
        const insideDialog = event.target.closest?.('[data-library-create-dialog]:not([hidden]), [data-library-add-dialog]:not([hidden])');
        const insidePickerControl = event.target.closest?.('#wangp-library-grid .wangp-library-card, #wangp-library-grid [data-library-selection-toolbar]');
        if (!insidePickerControl && !insideDialog
            && !event.target.closest?.('[data-library-selection-toggle]')) {
            send('wangp_library_action', {action: 'cancel_selection'});
        }
        const shell = host();
        if (shell) {
            for (const [panelSelector, toggleSelector] of [
                ['[data-library-filter]', '[data-library-filter-toggle]'],
                ['[data-library-info]', '[data-library-info-toggle]'],
                ['[data-runtime-panel]', '[data-runtime-toggle]']
            ]) {
                const panel = shell.querySelector(panelSelector);
                if (panel && !panel.hidden && !panel.contains(event.target)
                    && !event.target.closest?.(toggleSelector)) {
                    panel.hidden = true;
                }
            }
            const welcome = shell.querySelector('.app-welcome-backdrop:not([hidden])');
            if (welcome && !welcome.querySelector('.app-welcome')?.contains(event.target)) closeIntro();
            syncHeaderPopoverState(shell);
        }
        if (!shell || window.innerWidth > 900 || shell.contains(event.target)) return;
        if (document.documentElement.classList.contains('wangp-sidebar-auto-hidden')) return;
        autoHiddenDismissed = false;
        document.documentElement.classList.add('wangp-sidebar-auto-hidden');
        setCollapsed(shell, true);
        layout();
    }, true);
    document.addEventListener('change', event => {
        const path = event.composedPath ? event.composedPath() : [];
        const target = path.find(node => node instanceof Element && node.matches('[data-library-select], [data-trash-select]'));
        const checkbox = target || (event.target instanceof Element ? event.target.closest('[data-library-select], [data-trash-select]') : null);
        if (checkbox?.matches('[data-library-select]')) {
            syncLibrarySelection();
            const grid = root().querySelector('#wangp-library-grid');
            if (grid && grid.classList.contains('is-selecting') && !grid.classList.contains('is-picker')) {
                send('wangp_library_action', {action: 'select_media', id: checkbox.dataset.librarySelect, selected: checkbox.checked});
            }
        }
        if (checkbox?.matches('[data-trash-select]')) syncSelection('[data-trash-select]:checked', 'wangp_trash_selected');
        if (event.target.closest?.('[data-library-filter]')) filterLibrary();
    });
    document.addEventListener('input', event => {
        if (event.target.matches?.('[data-library-search]')) filterLibrary();
    });
    document.addEventListener('pointerover', event => {
        const card = event.target.closest?.('.wangp-library-card');
        if (!card || card.contains(event.relatedTarget) || event.pointerType !== 'mouse') return;
        const video = card.querySelector('[data-preview-video]');
        if (!video) return;
        clearTimeout(card._wangpPreviewTimer);
        card._wangpPreviewTimer = setTimeout(() => {
            video.play().catch(error => console.warn('Library video preview could not start.', error));
        }, 2000);
    });
    document.addEventListener('dragover', event => {
        if (event.target.closest?.('#wangp-library-content')) event.preventDefault();
    });
    document.addEventListener('drop', event => {
        if (!event.target.closest?.('#wangp-library-content') || !event.dataTransfer?.files?.length) return;
        event.preventDefault();
        const input = root().querySelector('#wangp-library-upload input[type="file"]');
        if (!input) {
            console.error('WanGP Library upload input is unavailable.');
            return;
        }
        try {
            input.files = event.dataTransfer.files;
            input.dispatchEvent(new Event('input', {bubbles: true}));
            input.dispatchEvent(new Event('change', {bubbles: true}));
        } catch (error) {
            console.error('Dropped Library media could not be uploaded.', error);
        }
    });
    document.addEventListener('pointerout', event => {
        const card = event.target.closest?.('.wangp-library-card');
        if (!card || card.contains(event.relatedTarget)) return;
        clearTimeout(card._wangpPreviewTimer);
        const video = card.querySelector('[data-preview-video]');
        if (video) {
            video.pause();
            video.currentTime = 0;
        }
        card.classList.remove('is-actions-open');
        const menu = card.querySelector('.wangp-library-menu');
        if (menu) menu.hidden = true;
    });
    document.addEventListener('click', event => {
        if (window.matchMedia('(hover: none)').matches) {
            const card = event.target.closest?.('.wangp-library-card');
            if (card && !event.target.closest('button, a, input, audio')) {
                card.classList.toggle('is-actions-open');
            }
        }
        if (!event.target.closest('.wangp-library-card')) {
            document.querySelectorAll('.wangp-library-menu:not([hidden])').forEach(menu => menu.hidden = true);
            document.querySelectorAll('.wangp-library-card.is-actions-open').forEach(card => card.classList.remove('is-actions-open'));
        }
    });
    document.addEventListener('keydown', event => {
        const backdrop = host()?.querySelector('.app-welcome-backdrop');
        if (event.key === 'Escape') { closeMenu(); closeIntro(); }
        if (event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.repeat && event.key.length === 1) {
            const link = host()?.querySelector(`.app-bar-utilities [aria-keyshortcuts="Alt+${CSS.escape(event.key.toUpperCase())}"]:not([hidden])`);
            if (link) { event.preventDefault(); window.WanGPAppBar.navigate(link.dataset.appRoute); }
        }
        if (event.key === 'Tab' && backdrop && !backdrop.hidden) {
            const buttons = Array.from(backdrop.querySelectorAll('button')).filter(button => button.offsetParent !== null && !button.disabled);
            const first = buttons[0], last = buttons[buttons.length - 1];
            if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
            else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
        }
        const menu = event.target.closest('.app-bar-menu');
        if (menu && ['ArrowUp', 'ArrowDown'].includes(event.key)) {
            event.preventDefault();
            const buttons = Array.from(menu.querySelectorAll('button:not([hidden])'));
            buttons[(buttons.indexOf(event.target) + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length].focus();
        }
    });
    // Measure the mounted links before paint, including when a catalog update replaces them.
    customElements.define('wangp-app-links', class extends HTMLElement {
        connectedCallback() { queueMicrotask(sync); }
    });
    const refresh = () => send('wangp_app_refresh', {});
    window.addEventListener('focus', refresh);
    window.addEventListener('storage', event => { if (event.key === catalogKey) refresh(); });
    window.addEventListener('resize', () => {
        syncLibraryHeader();
        layoutLibraryCards();
        layout();
    });
    window.setInterval(() => {
        const panel = host()?.querySelector('[data-runtime-panel]');
        if (!document.hidden && (!panel || panel.hidden || runtimeMetrics)) send('wangp_runtime_request', {});
    }, 1000);
    document.fonts.addEventListener('loadingdone', layout);
    lastCssText = root().querySelector('#wangp-app-bar-styles')?.textContent || '';
    refreshLiveStylesheet();
    window.setInterval(refreshLiveStylesheet, 1200);
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) refreshLiveStylesheet();
    });
})();
