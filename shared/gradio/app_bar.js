(function () {
    if (window.WanGPAppBar) return;
    const root = () => window.gradioApp ? window.gradioApp() : document;
    const host = () => root().querySelector('#wangp-app-bar');
    const nativeTabs = () => root().querySelector('.wangp-native-app-tabs');
    const basePath = window.WanGPAppLaunch?.base || new URL(window.gradio_config?.root || '/', location.href).pathname.replace(/\/?$/, '/');
    const catalogKey = 'wangp.appDiscovery.catalog:' + (window.WanGPAppLaunch?.base || new URL(window.gradio_config?.root || '/', location.href).pathname.replace(/\/?$/, '/'));
    const sidebarOrderKey = 'wangp.sidebarOrder:' + (window.WanGPAppLaunch?.base || new URL(window.gradio_config?.root || '/', location.href).pathname.replace(/\/?$/, '/'));
    let current = 'plugin_library', opener;
    let draggedEntry = null, orderBeforeDrag = '';
    let lastCssText = '', cssLoadWarningShown = false, autoHiddenDismissed = false;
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
        const shouldAutoHide = (width > 760 && width <= 900) || width <= 560;
        if (!shouldAutoHide || (width > 560 && width <= 760)) autoHiddenDismissed = false;
        document.documentElement.classList.toggle(
            'wangp-sidebar-auto-hidden',
            shouldAutoHide && !autoHiddenDismissed
        );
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
    function setTheme(shell, dark, save = true) {
        document.documentElement.classList.toggle('dark', dark);
        document.body.classList.toggle('dark', dark);
        const button = shell.querySelector('[data-theme-toggle]');
        if (button) {
            button.classList.toggle('is-dark', dark);
            button.title = dark ? 'Switch to light mode' : 'Switch to dark mode';
            button.setAttribute('aria-label', button.title);
        }
        if (save) storageSet('wangp.colorMode', dark ? 'dark' : 'light');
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
    function sync() {
        const shell = host(), native = nativeTabs();
        if (!shell?.querySelector('.app-bar')) return;
        const active = native?.querySelector(':scope > .tab-wrapper button[data-tab-id][aria-selected="true"]');
        if (!active) { layout(); return; }
        native.querySelector(':scope > .tab-wrapper').setAttribute('aria-hidden', 'true');
        current = active.dataset.tabId;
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
        },
        selected(target) {
            current = target;
            closeMenu();
            const link = host()?.querySelector(`[data-app-route="${CSS.escape(target)}"]`);
            if (link?.dataset.appIntroPending === 'true') intro(link.dataset.appPlugin, link);
            window.WanGPAddonNavigation?.selected(target);
            requestAnimationFrame(sync);
        },
        refresh() { requestAnimationFrame(() => { sync(); window.WanGPAddonNavigation?.refresh(); }); },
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
        }
    };
    document.addEventListener('click', event => {
        const button = event.target.closest('button');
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
        if (button?.hasAttribute('data-theme-toggle')) {
            setTheme(host(), !document.documentElement.classList.contains('dark'));
            return;
        }
        if (button?.hasAttribute('data-library-pick')) {
            window.WanGPAppBar.navigate(button.dataset.appRoute);
            send('wangp_library_action', {action: 'pick'});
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
    document.addEventListener('change', event => {
        const path = event.composedPath ? event.composedPath() : [];
        const target = path.find(node => node instanceof Element && node.matches('[data-library-select], [data-trash-select]'));
        const checkbox = target || (event.target instanceof Element ? event.target.closest('[data-library-select], [data-trash-select]') : null);
        if (checkbox?.matches('[data-library-select]')) syncSelection('[data-library-select]:checked', 'wangp_library_selected');
        if (checkbox?.matches('[data-trash-select]')) syncSelection('[data-trash-select]:checked', 'wangp_trash_selected');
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
    window.addEventListener('resize', layout);
    document.fonts.addEventListener('loadingdone', layout);
    lastCssText = root().querySelector('#wangp-app-bar-styles')?.textContent || '';
    refreshLiveStylesheet();
    window.setInterval(refreshLiveStylesheet, 1200);
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) refreshLiveStylesheet();
    });
})();
