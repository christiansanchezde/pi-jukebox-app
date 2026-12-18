"use strict";

(() => {
    const $ = (id) => document.getElementById(id);
    const csrf = document.querySelector('meta[name="csrf-token"]').content;
    const state = {
        folders: [],
        selected: null,
        libraryLoaded: false,
        metadataRevision: null,
        metadataFolder: null,
        metadataEditRevision: null,
        metadataReviewRevision: null,
        metadataBusy: false,
        metadataNeedsReview: false,
        mappings: {},
        defaultFolder: null,
        revision: null,
        mappingsLoaded: false,
        mappingBusy: false,
        editingUid: null,
        defaultDirty: false,
        reader: null,
        readerLoading: false,
        captureRequestId: null,
        capturePending: false,
        captureRequestedAt: null,
        cancelRequestedAt: null,
        captureBusy: false,
        removeUid: null,
        files: [],
        uploadBusy: false,
        allowedExtensions: [],
        maxUploadBytes: null,
        failures: new Set(),
    };

    class ApiError extends Error {
        constructor(message, status = 0) {
            super(message);
            this.status = status;
        }
    }

    function signInAgain() {
        stopAudio();
        window.location.assign("/login");
    }

    async function api(path, options = {}) {
        const headers = new Headers(options.headers || {});
        const method = (options.method || "GET").toUpperCase();
        if (method !== "GET" && method !== "HEAD") {
            headers.set("X-CSRF-Token", csrf);
        }
        const controller = new AbortController();
        const timeout = window.setTimeout(() => controller.abort(), 15000);
        let response;
        try {
            response = await fetch(path, {
                ...options,
                method,
                headers,
                credentials: "same-origin",
                signal: controller.signal,
            });
        } catch (error) {
            throw new ApiError(method === "GET"
                ? "Could not reach the jukebox. Check the connection and try again."
                : "The connection was interrupted. The change may have completed; refresh before trying again.");
        } finally {
            window.clearTimeout(timeout);
        }
        if (response.status === 401) {
            signInAgain();
            throw new ApiError("Your session has expired. Please sign in again.", 401);
        }
        let data = {};
        try {
            data = await response.json();
        } catch (error) {
            if (response.ok && response.status !== 204) {
                throw new ApiError("The jukebox returned an unexpected response.", response.status);
            }
        }
        if (!response.ok) {
            throw new ApiError(typeof data.error === "string" ? data.error : `Request failed (${response.status}).`, response.status);
        }
        return data;
    }

    function jsonRequest(method, body) {
        return {
            method,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        };
    }

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function message(text) {
        $("error-notice").hidden = true;
        $("notice").textContent = text;
        $("notice").hidden = false;
    }

    function errorMessage(text) {
        $("notice").hidden = true;
        $("error-notice").textContent = text;
        $("error-notice").hidden = false;
    }

    function markConnection(resource, failed) {
        if (failed) state.failures.add(resource);
        else state.failures.delete(resource);
        const offline = !navigator.onLine || state.failures.size > 0;
        const status = $("connection-status");
        status.dataset.state = offline ? "offline" : "connected";
        status.lastChild.textContent = offline ? " Connection issue" : " Connected";
        const notice = $("connection-notice");
        notice.hidden = !offline;
        if (offline) {
            notice.textContent = "Some information may be out of date. Check your connection and use Refresh to retry.";
        }
    }

    function formatBytes(value) {
        if (!Number.isFinite(Number(value)) || value === null || value === undefined) return "—";
        let size = Math.max(0, Number(value));
        const units = ["B", "KiB", "MiB", "GiB", "TiB"];
        let index = 0;
        while (size >= 1024 && index < units.length - 1) {
            size /= 1024;
            index += 1;
        }
        return `${index === 0 ? Math.round(size) : size.toFixed(size < 10 ? 1 : 0)} ${units[index]}`;
    }

    function emptyState(title, description) {
        const wrapper = el("div", "empty-state");
        const icon = el("span", "empty-icon", "♫");
        icon.setAttribute("aria-hidden", "true");
        wrapper.append(icon, el("strong", "", title), el("p", "", description));
        return wrapper;
    }

    function selectedFolder() {
        return state.folders.find((folder) => folder.name === state.selected);
    }

    function folderLabel(name) {
        const folder = state.folders.find((item) => item.name === name);
        return folder && folder.displayName !== name
            ? `${folder.displayName} (Folder ${name})`
            : `Folder ${name}`;
    }

    let audioGeneration = 0;
    function stopAudio() {
        audioGeneration += 1;
        const player = $("audio-player");
        player.pause();
        if (player.hasAttribute("src")) {
            player.removeAttribute("src");
            player.load();
        }
        $("audio-preview").hidden = true;
        $("audio-error").hidden = true;
        $("audio-title").textContent = "";
    }

    function showAudioError() {
        $("audio-error").textContent = "This song could not be played on this computer. The file, connection, or browser audio format may be unavailable.";
        $("audio-error").hidden = false;
    }

    function playOnComputer(folder, track) {
        stopAudio();
        const player = $("audio-player");
        const generation = audioGeneration;
        $("audio-title").textContent = track.name;
        $("audio-preview").hidden = false;
        player.src = `/api/audio/${encodeURIComponent(folder.name)}/${encodeURIComponent(track.name)}`;
        const result = player.play();
        if (result && typeof result.catch === "function") {
            result.catch((error) => {
                if (generation !== audioGeneration || !player.hasAttribute("src")) return;
                if (error.name === "NotAllowedError") {
                    $("audio-error").textContent = "Your browser paused playback. Use the audio controls to start the song.";
                    $("audio-error").hidden = false;
                } else {
                    showAudioError();
                }
            });
        }
    }

    function renderLibrary() {
        const focused = document.activeElement;
        const focusedFolder = focused && focused.classList.contains("folder-item") ? focused.dataset.folder : null;
        const focusedTrack = focused && focused.dataset.previewTrack;
        const query = $("library-search").value.trim().toLocaleLowerCase();
        const matchesFolder = (folder) =>
            [folder.name, folder.displayName, folder.description].some((text) => text.toLocaleLowerCase().includes(query));
        const visible = state.folders.filter((folder) =>
            matchesFolder(folder) ||
            folder.tracks.some((track) => track.name.toLocaleLowerCase().includes(query))
        );
        const folderList = $("folder-list");
        folderList.replaceChildren();
        $("folder-count").textContent = state.folders.length;
        $("folder-count-badge").textContent = state.folders.length;
        $("track-count").textContent = state.folders.reduce((total, folder) => total + folder.tracks.length, 0);
        $("open-upload").disabled = !state.libraryLoaded || state.folders.length === 0;
        $("folder-upload").disabled = !state.libraryLoaded || !selectedFolder();
        $("edit-folder-details").disabled = !state.libraryLoaded || !selectedFolder() || state.metadataRevision === null;

        if (!visible.length) {
            folderList.append(el("p", "empty-small", query ? "No folders or songs match your search." : "No folders yet. Create one to get started."));
        }
        visible.forEach((folder) => {
            const button = el("button", "folder-item");
            button.type = "button";
            button.dataset.folder = folder.name;
            button.setAttribute("aria-controls", "selected-folder");
            if (folder.name === state.selected) button.setAttribute("aria-current", "true");
            const icon = el("span", "folder-symbol", "▤");
            icon.setAttribute("aria-hidden", "true");
            const count = Object.values(state.mappings).filter((value) => value === folder.name).length;
            const cardText = state.mappingsLoaded ? `${count} ${count === 1 ? "card" : "cards"}` : "cards unavailable";
            const folderMeta = `Folder ${folder.name} · ${folder.tracks.length} ${folder.tracks.length === 1 ? "song" : "songs"} · ${cardText}`;
            button.append(icon, el("strong", "folder-name", folder.displayName));
            if (folder.description) button.append(el("span", "folder-description", folder.description));
            button.append(el("span", "folder-number", folderMeta));
            button.setAttribute("aria-label", `${folder.displayName}, ${folderMeta}${folder.description ? `, ${folder.description}` : ""}`);
            button.addEventListener("click", () => {
                if (state.selected !== folder.name) stopAudio();
                state.selected = folder.name;
                renderLibrary();
                const selected = folderList.querySelector('[aria-current="true"]');
                if (selected) selected.focus();
            });
            folderList.append(button);
        });

        const folder = selectedFolder();
        const list = $("track-list");
        list.replaceChildren();
        if (!folder) {
            $("selected-folder").textContent = "Choose a folder";
            $("selected-summary").textContent = "Your songs will appear here.";
            $("selected-description").hidden = true;
            list.append(emptyState("Nothing selected yet", "Choose a folder to see the songs inside."));
            return;
        }
        $("selected-folder").textContent = folder.displayName;
        $("selected-summary").textContent = `Folder ${folder.name} · ${folder.tracks.length} ${folder.tracks.length === 1 ? "song" : "songs"}`;
        $("selected-description").textContent = folder.description;
        $("selected-description").hidden = !folder.description;
        const tracks = query && !matchesFolder(folder)
            ? folder.tracks.filter((track) => track.name.toLocaleLowerCase().includes(query))
            : folder.tracks;
        if (!tracks.length) {
            list.append(emptyState(query && folder.tracks.length ? "No matching songs" : "This folder is empty", query && folder.tracks.length ? "Try a different search." : "Add songs when you’re ready to listen."));
        }
        tracks.forEach((track, index) => {
            const row = el("div", "track-row");
            const icon = el("span", "track-icon", "♫");
            icon.setAttribute("aria-hidden", "true");
            const play = el("button", "button button-secondary button-small", "Play on this computer");
            play.type = "button";
            play.dataset.previewTrack = track.name;
            play.setAttribute("aria-label", `Play ${track.name} on this computer`);
            play.addEventListener("click", () => playOnComputer(folder, track));
            row.append(el("span", "track-number", String(index + 1).padStart(2, "0")), icon, el("span", "track-name", track.name), el("span", "track-size", formatBytes(track.bytes)), play);
            list.append(row);
        });
        if (focusedFolder) {
            const match = Array.from(folderList.querySelectorAll(".folder-item")).find((button) => button.dataset.folder === focusedFolder);
            if (match) match.focus();
        } else if (focusedTrack) {
            const match = Array.from(list.querySelectorAll("[data-preview-track]")).find((button) => button.dataset.previewTrack === focusedTrack);
            if (match) match.focus();
        }
    }

    function updateFolderOptions(select, preferred) {
        const value = preferred === undefined ? select.value : (preferred || "");
        select.replaceChildren();
        const placeholder = el("option", "", "Choose a folder");
        placeholder.value = "";
        select.append(placeholder);
        state.folders.forEach((folder) => {
            const option = el("option", "", folderLabel(folder.name));
            option.value = folder.name;
            select.append(option);
        });
        if (value && !state.folders.some((folder) => folder.name === value)) {
            const missing = el("option", "", `${value} (folder unavailable)`);
            missing.value = value;
            missing.disabled = true;
            select.append(missing);
        }
        select.value = value;
    }

    function syncFolderOptions() {
        updateFolderOptions($("mapping-folder"));
        updateFolderOptions($("upload-folder"));
        updateFolderOptions($("default-folder"), state.defaultDirty ? undefined : state.defaultFolder);
        updateMappingControls();
    }

    let libraryLoadSequence = 0;
    async function loadLibrary() {
        const sequence = ++libraryLoadSequence;
        try {
            const data = await api("/api/library");
            if (sequence !== libraryLoadSequence) return false;
            state.folders = Array.isArray(data.folders) ? data.folders.map((folder) => ({
                name: String(folder.name),
                displayName: typeof folder.display_name === "string" && folder.display_name.trim() ? folder.display_name : String(folder.name),
                description: typeof folder.description === "string" ? folder.description : "",
                tracks: Array.isArray(folder.tracks) ? folder.tracks.map((track) => ({ name: String(track.name), bytes: track.bytes })) : [],
            })) : [];
            state.metadataRevision = typeof data.metadata_revision === "string" && /^[0-9a-f]{64}$/i.test(data.metadata_revision)
                ? data.metadata_revision : null;
            const warning = typeof data.metadata_warning === "string" && data.metadata_warning
                ? data.metadata_warning
                : state.metadataRevision === null ? "Folder details are unavailable. You can still browse and use the library." : "";
            $("metadata-warning").textContent = warning;
            $("metadata-warning").hidden = !warning;
            if ($("metadata-dialog").open && state.metadataRevision === null) {
                state.metadataNeedsReview = true;
                state.metadataEditRevision = null;
                state.metadataReviewRevision = null;
                $("metadata-conflict").hidden = false;
                $("metadata-latest-title").textContent = "Unavailable";
                $("metadata-latest-description").textContent = "Unavailable";
                $("metadata-refresh").hidden = false;
                $("metadata-review").hidden = true;
                showMetadataError("Folder details are unavailable. Your edits are still here; refresh the latest details before saving.");
            }
            if ($("metadata-dialog").open) setMetadataBusy(state.metadataBusy);
            state.libraryLoaded = true;
            state.allowedExtensions = Array.isArray(data.allowed_extensions) ? data.allowed_extensions.map((ext) => String(ext).toLowerCase().replace(/^\./, "")) : [];
            state.maxUploadBytes = Number.isFinite(Number(data.max_upload_bytes)) && Number(data.max_upload_bytes) > 0 ? Number(data.max_upload_bytes) : null;
            $("free-space").textContent = formatBytes(data.free_bytes);
            const formatText = state.allowedExtensions.length ? state.allowedExtensions.map((ext) => `.${ext}`).join(", ") : "Audio files";
            $("upload-files").accept = state.allowedExtensions.map((ext) => `.${ext}`).join(",");
            $("upload-restrictions").textContent = `${formatText}${state.maxUploadBytes ? ` · Up to ${formatBytes(state.maxUploadBytes)} per file` : ""} · 25 files and 128 MiB per request, including upload overhead`;
            if (!selectedFolder()) {
                stopAudio();
                state.selected = state.folders.length ? state.folders[0].name : null;
            }
            renderLibrary();
            syncFolderOptions();
            if (state.mappingsLoaded) renderMappings();
            markConnection("library", false);
            return true;
        } catch (error) {
            if (sequence !== libraryLoadSequence || error.status === 401) return false;
            markConnection("library", true);
            if (!state.libraryLoaded) $("folder-list").replaceChildren(el("p", "empty-small", "Could not load the library. Use Refresh to try again."));
            return false;
        }
    }

    function updateMappingControls() {
        const disabled = state.mappingBusy || !state.mappingsLoaded || !state.libraryLoaded || state.revision === null;
        $("save-mapping").disabled = disabled || !state.folders.length;
        $("save-default").disabled = disabled || !state.folders.length;
        $("clear-default").disabled = disabled;
        $("clear-default").hidden = !state.defaultFolder;
        document.querySelectorAll(".mapping-actions button").forEach((button) => { button.disabled = disabled; });
    }

    function renderMappings() {
        const list = $("mappings-list");
        list.replaceChildren();
        const entries = Object.entries(state.mappings).filter(([uid]) => uid !== "DEFAULT");
        entries.sort(([a], [b]) => a.localeCompare(b));
        $("mapping-count").textContent = entries.length;
        if (!entries.length) list.append(el("p", "empty-small", "No card assignments yet. Scan a card or enter an ID to get started."));
        entries.forEach(([uid, folder]) => {
            const row = el("div", "mapping-row");
            const uidNode = el("span", "mapping-uid", uid);
            const folderNode = el("span", "mapping-folder", `→ ${folderLabel(folder)}`);
            const actions = el("div", "mapping-actions");
            const edit = el("button", "button button-quiet button-small", "Edit");
            edit.type = "button";
            edit.setAttribute("aria-label", `Edit assignment for ${uid}`);
            edit.addEventListener("click", () => {
                state.editingUid = uid;
                $("mapping-uid").value = uid;
                updateFolderOptions($("mapping-folder"), folder);
                $("mapping-form-title").textContent = "Edit assignment";
                $("cancel-edit").hidden = false;
                $("mapping-uid").focus();
            });
            const remove = el("button", "button button-quiet button-small", "Remove");
            remove.type = "button";
            remove.setAttribute("aria-label", `Remove assignment for ${uid}`);
            remove.addEventListener("click", () => askRemove(uid, folder));
            actions.append(edit, remove);
            row.append(uidNode, folderNode, actions);
            list.append(row);
        });
        updateFolderOptions($("default-folder"), state.defaultDirty ? undefined : state.defaultFolder);
        updateMappingControls();
    }

    let mappingLoadSequence = 0;
    async function loadMappings() {
        const sequence = ++mappingLoadSequence;
        try {
            const data = await api("/api/mappings");
            if (sequence !== mappingLoadSequence) return;
            if (typeof data.revision !== "string") throw new ApiError("Mapping revision is unavailable.");
            state.mappings = data.mappings && typeof data.mappings === "object" ? data.mappings : {};
            state.defaultFolder = typeof data.default === "string" ? data.default : null;
            state.revision = data.revision;
            state.mappingsLoaded = true;
            renderMappings();
            if (state.libraryLoaded) renderLibrary();
            markConnection("mappings", false);
        } catch (error) {
            if (sequence !== mappingLoadSequence || error.status === 401) return;
            markConnection("mappings", true);
            if (!state.mappingsLoaded) $("mappings-list").replaceChildren(el("p", "empty-small", "Could not load assignments. Use Refresh to try again."));
        }
    }

    function resetMappingForm() {
        state.editingUid = null;
        $("mapping-form").reset();
        $("mapping-form-title").textContent = "Assign a card";
        $("cancel-edit").hidden = true;
    }

    async function mappingMutation(action, success) {
        if (state.mappingBusy || state.revision === null) return;
        state.mappingBusy = true;
        updateMappingControls();
        try {
            await action(state.revision);
            success();
            await loadMappings();
        } catch (error) {
            if (error.status === 401) return;
            if (error.status === 409 || error.status === 412) {
                await loadMappings();
                errorMessage(`${error.message} Review the refreshed assignments and your changes before trying again.`);
            } else {
                errorMessage(error.message);
            }
        } finally {
            state.mappingBusy = false;
            updateMappingControls();
        }
    }

    function askRemove(uid, folder) {
        state.removeUid = uid;
        $("remove-title").textContent = uid === "DEFAULT" ? "Clear default folder?" : "Remove assignment?";
        $("remove-description").textContent = uid === "DEFAULT"
            ? `Remove ${folderLabel(folder)} as the default folder? The folder and its songs will stay.`
            : `Remove the assignment from card ${uid} to ${folderLabel(folder)}? The card and songs will stay unchanged.`;
        $("remove-confirm").textContent = uid === "DEFAULT" ? "Clear default" : "Remove assignment";
        $("remove-dialog").showModal();
    }

    function readerDate(value) {
        if (!value) return "";
        const date = new Date(typeof value === "number" && value < 100000000000 ? value * 1000 : value);
        return Number.isNaN(date.getTime()) ? "" : `Seen ${date.toLocaleString()}`;
    }

    function isMatchingCapture(reader) {
        return state.captureRequestId !== null && reader.capture_id != null &&
            String(state.captureRequestId) === String(reader.capture_id);
    }

    function renderReader() {
        const reader = state.reader;
        const badge = $("reader-badge");
        const connectionFailed = state.failures.has("reader");
        const available = reader && reader.available && !connectionFailed;
        const matching = reader && isMatchingCapture(reader);
        const scanState = reader && reader.capture_state;
        const learning = Boolean(reader && reader.learning);
        const active = Boolean(learning || (matching && ["waiting-removal", "armed"].includes(scanState)));

        $("reader-current").textContent = available && reader.uid ? String(reader.uid) : "—";
        $("reader-last").textContent = reader && reader.last_uid ? String(reader.last_uid) : "—";
        $("reader-seen").textContent = reader ? readerDate(reader.seen_at) : "";
        $("use-last").disabled = !(reader && reader.last_uid);
        $("use-capture").disabled = !(available && matching && scanState === "captured" && reader.capture_uid);
        $("capture-button").disabled = !available || state.captureBusy || state.capturePending || state.cancelRequestedAt !== null || active;
        $("cancel-capture").hidden = !(state.captureRequestId !== null && (state.capturePending || active) && state.cancelRequestedAt === null);
        $("cancel-capture").disabled = state.captureBusy;

        if (!available) {
            badge.textContent = connectionFailed ? "Connection issue" : "Unavailable";
            badge.className = "pill pill-offline";
            $("capture-message").textContent = state.capturePending || state.cancelRequestedAt !== null || active
                ? "Reader status is unavailable. The scan’s status and playback muting cannot be confirmed; refresh to check the reader."
                : "The reader is unavailable. Check the jukebox and refresh before starting a scan.";
        } else if (state.cancelRequestedAt !== null) {
            badge.textContent = "Cancelling";
            badge.className = "pill pill-warning";
            $("capture-message").textContent = "Cancellation requested. Waiting for a fresh reader status before confirming the scan has stopped.";
        } else if (state.capturePending && !matching) {
            badge.textContent = "Pending";
            badge.className = "pill pill-warning";
            $("capture-message").textContent = state.captureRequestedAt && Date.now() - state.captureRequestedAt > 30000
                ? "The reader did not acknowledge this request within 30 seconds. Its status is unknown; check the reader or cancel."
                : "Scan requested; waiting for the reader to acknowledge it. Playback is not confirmed muted yet.";
        } else if (matching && scanState === "waiting-removal") {
            badge.textContent = "Scanning";
            badge.className = "pill pill-warning";
            $("capture-message").textContent = "Remove the card currently on the reader, then present the card you want to capture. Playback is muted during the scan.";
        } else if (matching && scanState === "armed") {
            badge.textContent = "Scanning";
            badge.className = "pill pill-warning";
            $("capture-message").textContent = "Place the card you want to capture on the reader. Playback is muted during the scan.";
        } else if (matching && scanState === "captured" && reader.capture_uid) {
            badge.textContent = "Captured";
            badge.className = "pill pill-ready";
            $("capture-message").textContent = `Captured ${reader.capture_uid}. Remove the card if it is still on the reader; playback stays muted until removal. Use the ID below, then save an assignment separately.`;
        } else if (matching && scanState === "timed-out") {
            badge.textContent = "Timed out";
            badge.className = "pill pill-warning";
            $("capture-message").textContent = "The scan timed out. If a card is still on the reader, remove it before trying again; playback may remain muted until removal.";
        } else if (matching && scanState === "cancelled") {
            badge.textContent = "Cancelled";
            badge.className = "pill pill-neutral";
            $("capture-message").textContent = "The scan was cancelled. If a card is still on the reader, remove it; playback may remain muted until removal.";
        } else if (learning) {
            badge.textContent = "Scan in progress";
            badge.className = "pill pill-warning";
            $("capture-message").textContent = "A scan is in progress. Wait for the reader to report its state.";
        } else {
            badge.textContent = "Ready";
            badge.className = "pill pill-ready";
            $("capture-message").textContent = "Start a scan, then wait for confirmation before presenting a card. If a card is already present, remove it when prompted.";
        }
    }

    async function loadReader() {
        if (state.readerLoading) return;
        state.readerLoading = true;
        try {
            const data = await api("/api/reader");
            state.reader = data;
            if (!state.capturePending && data.capture_id != null &&
                (data.learning || ["waiting-removal", "armed", "captured"].includes(data.capture_state))) {
                state.captureRequestId = data.capture_id;
            }
            if (isMatchingCapture(data)) state.capturePending = false;
            const updatedAt = readerTimestamp(data.updated_at);
            if (state.cancelRequestedAt !== null && data.available && Number.isFinite(updatedAt) &&
                (updatedAt > state.cancelRequestedAt || (isMatchingCapture(data) && data.capture_state === "cancelled")) && !data.learning &&
                !["waiting-removal", "armed"].includes(data.capture_state)) {
                state.cancelRequestedAt = null;
                state.capturePending = false;
            }
            markConnection("reader", false);
        } catch (error) {
            if (error.status !== 401) markConnection("reader", true);
        } finally {
            state.readerLoading = false;
            renderReader();
        }
    }

    function useUid(value) {
        if (!value) return;
        resetMappingForm();
        const uid = String(value).toUpperCase();
        $("mapping-uid").value = uid;
        if (Object.prototype.hasOwnProperty.call(state.mappings, uid)) {
            state.editingUid = uid;
            updateFolderOptions($("mapping-folder"), state.mappings[uid]);
            $("mapping-form-title").textContent = "Edit assignment";
            $("cancel-edit").hidden = false;
        }
        $("mapping-uid").focus();
        message(state.editingUid
            ? "This card already has an assignment. Review its folder and save to update it."
            : "ID added to the form. Choose a folder and save to create an assignment.");
    }

    function readerTimestamp(value) {
        if (typeof value === "number") return value * 1000;
        return value ? Date.parse(value) : NaN;
    }

    function showUploadError(text) {
        $("upload-error").textContent = text;
        $("upload-error").hidden = false;
    }

    function renderFiles() {
        const list = $("upload-file-list");
        list.replaceChildren();
        state.files.forEach((file, index) => {
            const row = el("div", "upload-file-row");
            const remove = el("button", "button button-quiet button-small", "Remove");
            remove.type = "button";
            remove.disabled = state.uploadBusy;
            remove.setAttribute("aria-label", `Remove ${file.name} from upload`);
            remove.addEventListener("click", () => {
                state.files.splice(index, 1);
                renderFiles();
            });
            row.append(el("span", "", file.name), el("span", "", formatBytes(file.size)), remove);
            list.append(row);
        });
    }

    function addFiles(files) {
        if (state.uploadBusy) return;
        state.files.push(...Array.from(files));
        $("upload-error").hidden = true;
        renderFiles();
    }

    function validateUpload() {
        const folder = state.folders.find((item) => item.name === $("upload-folder").value);
        if (!folder) return "Choose a destination folder.";
        if (!state.files.length) return "Choose at least one file.";
        if (state.files.length > 25) return "Choose no more than 25 files per upload.";
        const existing = new Set(folder.tracks.map((track) => track.name.toLocaleLowerCase()));
        const selected = new Set();
        let total = 0;
        for (const file of state.files) {
            const name = file.name.toLocaleLowerCase();
            const extension = name.includes(".") ? name.split(".").pop() : "";
            if (state.allowedExtensions.length && !state.allowedExtensions.includes(extension)) return `${file.name} has an unsupported file type.`;
            if (existing.has(name) || selected.has(name)) return `${file.name} already exists in this folder or selection. Rename or remove the duplicate.`;
            if (state.maxUploadBytes && file.size > state.maxUploadBytes) return `${file.name} exceeds the ${formatBytes(state.maxUploadBytes)} per-file limit.`;
            selected.add(name);
            total += file.size;
        }
        if (total >= 128 * 1024 * 1024) return "The selected files exceed the 128 MiB request limit. Choose fewer files; uploads also require a little extra space for request overhead.";
        return null;
    }

    function setUploadBusy(busy) {
        state.uploadBusy = busy;
        $("upload-folder").disabled = busy;
        $("upload-files").disabled = busy;
        $("upload-submit").disabled = busy;
        $("upload-cancel").disabled = busy;
        $("upload-dialog").querySelector(".dialog-close").disabled = busy;
        renderFiles();
    }

    function uploadFiles() {
        const validationError = validateUpload();
        if (validationError) {
            showUploadError(validationError);
            return;
        }
        $("upload-error").hidden = true;
        const folder = $("upload-folder").value;
        const form = new FormData();
        form.append("folder", folder);
        state.files.forEach((file) => form.append("files", file));
        const request = new XMLHttpRequest();
        request.open("POST", "/api/uploads");
        request.setRequestHeader("X-CSRF-Token", csrf);
        request.timeout = 600000;
        setUploadBusy(true);
        $("upload-progress-wrap").hidden = false;
        $("upload-progress").value = 0;
        $("upload-percent").textContent = "0%";
        $("upload-progress-label").textContent = "Uploading…";
        request.upload.addEventListener("progress", (event) => {
            if (!event.lengthComputable) {
                $("upload-progress").removeAttribute("value");
                $("upload-percent").textContent = "";
                return;
            }
            const percent = Math.min(99, Math.round((event.loaded / event.total) * 100));
            $("upload-progress").value = percent;
            $("upload-percent").textContent = `${percent}%`;
            if (event.loaded >= event.total) $("upload-progress-label").textContent = "Processing on the jukebox…";
        });
        request.addEventListener("load", async () => {
            if (request.status === 401) {
                signInAgain();
                return;
            }
            let data = {};
            try { data = JSON.parse(request.responseText); } catch (error) { /* Report the HTTP status below. */ }
            if (request.status >= 200 && request.status < 300) {
                $("upload-progress").value = 100;
                $("upload-percent").textContent = "100%";
                setUploadBusy(false);
                $("upload-dialog").close();
                state.files = [];
                renderFiles();
                if (state.selected !== folder) stopAudio();
                state.selected = folder;
                await loadLibrary();
                const count = Array.isArray(data.uploaded) ? data.uploaded.length : null;
                message(count === null ? "Upload complete. Your library has been refreshed." : `${count} ${count === 1 ? "song" : "songs"} uploaded.`);
            } else {
                setUploadBusy(false);
                showUploadError(typeof data.error === "string" ? data.error : `Upload failed (${request.status}). Refresh the library before retrying.`);
                loadLibrary();
            }
        });
        const uncertainUpload = () => {
            setUploadBusy(false);
            showUploadError("The upload connection was interrupted. Some files may have arrived; refresh the library before retrying.");
            loadLibrary();
        };
        request.addEventListener("error", uncertainUpload);
        request.addEventListener("timeout", uncertainUpload);
        request.send(form);
    }

    function showTab(id, focusPanel = false) {
        const previous = document.querySelector('.nav-tab[aria-selected="true"]');
        const next = $(id + "-tab");
        if (previous !== next) stopAudio();
        ["library", "tags"].forEach((name) => {
            const selected = name === id;
            const tab = $(name + "-tab");
            tab.setAttribute("aria-selected", String(selected));
            tab.tabIndex = selected ? 0 : -1;
            $(name).hidden = !selected;
        });
        if (focusPanel) $(id).focus();
    }

    const tabs = [$("library-tab"), $("tags-tab")];
    tabs.forEach((tab, index) => {
        tab.addEventListener("click", () => showTab(index === 0 ? "library" : "tags"));
        tab.addEventListener("keydown", (event) => {
            if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
            event.preventDefault();
            const next = event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - index;
            showTab(next === 0 ? "library" : "tags");
            tabs[next].focus();
        });
    });
    if (window.location.hash === "#tags") showTab("tags");
    document.querySelectorAll('form[action="/logout"]').forEach((form) => {
        form.addEventListener("submit", stopAudio);
    });
    window.addEventListener("pagehide", stopAudio);
    $("audio-player").addEventListener("error", () => {
        if ($("audio-player").hasAttribute("src") && !$("audio-preview").hidden) showAudioError();
    });

    function setMetadataBusy(busy) {
        state.metadataBusy = busy;
        $("metadata-title").disabled = busy;
        $("metadata-description").disabled = busy;
        $("metadata-cancel").disabled = busy;
        $("metadata-dialog").querySelector(".dialog-close").disabled = busy;
        $("metadata-refresh").disabled = busy;
        $("metadata-review").disabled = busy || state.metadataRevision === null || state.metadataReviewRevision === null;
        $("metadata-save").disabled = busy || state.metadataRevision === null || state.metadataNeedsReview || state.metadataEditRevision === null;
    }

    function showMetadataError(text) {
        $("metadata-error").textContent = text;
        $("metadata-error").hidden = false;
    }

    async function refreshMetadataForReview() {
        setMetadataBusy(true);
        state.metadataReviewRevision = null;
        $("metadata-latest-title").textContent = "Unavailable";
        $("metadata-latest-description").textContent = "Unavailable";
        const loaded = await loadLibrary();
        const folder = state.folders.find((item) => item.name === state.metadataFolder);
        if (loaded && folder && state.metadataRevision !== null) {
            state.metadataReviewRevision = state.metadataRevision;
            $("metadata-latest-title").textContent = folder.displayName;
            $("metadata-latest-description").textContent = folder.description || "(none)";
            $("metadata-error").hidden = true;
            $("metadata-refresh").hidden = true;
            $("metadata-review").hidden = false;
        } else {
            showMetadataError("Could not refresh the latest folder details. Your edits are still here; try refreshing again.");
            $("metadata-refresh").hidden = false;
            $("metadata-review").hidden = true;
        }
        setMetadataBusy(false);
    }

    $("edit-folder-details").addEventListener("click", () => {
        const folder = selectedFolder();
        if (!folder || state.metadataRevision === null) return;
        state.metadataFolder = folder.name;
        state.metadataEditRevision = state.metadataRevision;
        state.metadataReviewRevision = null;
        state.metadataNeedsReview = false;
        $("metadata-folder-name").textContent = `Folder ${folder.name}`;
        $("metadata-title").value = folder.displayName === folder.name ? "" : folder.displayName;
        $("metadata-description").value = folder.description;
        $("metadata-error").hidden = true;
        $("metadata-conflict").hidden = true;
        $("metadata-refresh").hidden = true;
        $("metadata-review").hidden = true;
        setMetadataBusy(false);
        $("metadata-dialog").showModal();
        $("metadata-title").focus();
    });
    $("metadata-dialog").addEventListener("cancel", (event) => {
        if (state.metadataBusy) event.preventDefault();
    });
    $("metadata-refresh").addEventListener("click", () => {
        if (!state.metadataBusy) refreshMetadataForReview();
    });
    $("metadata-review").addEventListener("click", () => {
        if (state.metadataBusy || state.metadataRevision === null || state.metadataReviewRevision === null) return;
        state.metadataEditRevision = state.metadataReviewRevision;
        state.metadataReviewRevision = null;
        state.metadataNeedsReview = false;
        $("metadata-conflict").hidden = true;
        $("metadata-error").hidden = true;
        setMetadataBusy(false);
        $("metadata-save").focus();
    });
    $("metadata-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        if (state.metadataBusy || state.metadataRevision === null || state.metadataNeedsReview || state.metadataEditRevision === null || !state.metadataFolder) return;
        const name = state.metadataFolder;
        const body = {
            title: $("metadata-title").value,
            description: $("metadata-description").value,
            revision: state.metadataEditRevision,
        };
        $("metadata-error").hidden = true;
        setMetadataBusy(true);
        try {
            await api(`/api/folders/${encodeURIComponent(name)}/metadata`, jsonRequest("POST", body));
            if ($("metadata-dialog").open) $("metadata-dialog").close();
            const loaded = await loadLibrary();
            message(loaded ? `Details for Folder ${name} saved.` : `Details for Folder ${name} saved, but the library could not be refreshed.`);
        } catch (error) {
            if (error.status === 401) return;
            if (error.status === 409 || error.status === 412 || error.status === 0 || (error.status >= 200 && error.status < 300)) {
                state.metadataNeedsReview = true;
                state.metadataEditRevision = null;
                $("metadata-conflict").hidden = false;
                await refreshMetadataForReview();
            } else {
                showMetadataError(error.message);
            }
        } finally {
            setMetadataBusy(false);
        }
    });

    $("library-search").addEventListener("input", renderLibrary);
    $("refresh-button").addEventListener("click", () => {
        loadLibrary();
        loadMappings();
        loadReader();
    });
    window.addEventListener("offline", () => markConnection("browser", true));
    window.addEventListener("online", () => {
        markConnection("browser", false);
        loadLibrary();
        loadMappings();
        loadReader();
    });

    document.querySelectorAll("[data-close]").forEach((button) => {
        button.addEventListener("click", () => $(button.dataset.close).close());
    });
    $("upload-dialog").addEventListener("cancel", (event) => {
        if (state.uploadBusy) event.preventDefault();
    });
    $("open-folder").addEventListener("click", () => {
        $("folder-form").reset();
        $("folder-error").hidden = true;
        $("folder-dialog").showModal();
        $("new-folder-name").focus();
    });
    $("folder-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const name = $("new-folder-name").value.trim();
        if (!name || name === "." || name === ".." || /[/\\]/.test(name)) {
            $("folder-error").textContent = "Choose a folder name without slashes or path separators.";
            $("folder-error").hidden = false;
            return;
        }
        $("folder-error").hidden = true;
        $("create-folder").disabled = true;
        try {
            await api("/api/folders", jsonRequest("POST", { name }));
            if ($("folder-dialog").open) $("folder-dialog").close();
            if (state.selected !== name) stopAudio();
            state.selected = name;
            await loadLibrary();
            message(`Folder “${name}” created.`);
        } catch (error) {
            if (error.status !== 401) {
                if ($("folder-dialog").open) {
                    $("folder-error").textContent = error.message;
                    $("folder-error").hidden = false;
                } else {
                    errorMessage(error.message);
                }
            }
        } finally {
            $("create-folder").disabled = false;
        }
    });

    function openUpload() {
        state.files = [];
        $("upload-files").value = "";
        $("upload-error").hidden = true;
        $("upload-progress-wrap").hidden = true;
        updateFolderOptions($("upload-folder"), state.selected);
        renderFiles();
        $("upload-dialog").showModal();
    }
    $("open-upload").addEventListener("click", openUpload);
    $("folder-upload").addEventListener("click", openUpload);
    $("upload-files").addEventListener("change", (event) => {
        addFiles(event.target.files);
        event.target.value = "";
    });
    const dropZone = document.querySelector(".file-picker");
    ["dragenter", "dragover"].forEach((name) => dropZone.addEventListener(name, (event) => {
        event.preventDefault();
        if (!state.uploadBusy) dropZone.classList.add("dragging");
    }));
    ["dragleave", "drop"].forEach((name) => dropZone.addEventListener(name, (event) => {
        event.preventDefault();
        dropZone.classList.remove("dragging");
        if (name === "drop" && event.dataTransfer) addFiles(event.dataTransfer.files);
    }));
    $("upload-form").addEventListener("submit", (event) => {
        event.preventDefault();
        if (!state.uploadBusy) uploadFiles();
    });

    $("mapping-uid").addEventListener("input", (event) => {
        const start = event.target.selectionStart;
        event.target.value = event.target.value.toUpperCase();
        if (start !== null) event.target.setSelectionRange(start, start);
    });
    $("mapping-form").addEventListener("submit", (event) => {
        event.preventDefault();
        const uid = $("mapping-uid").value.trim().toUpperCase();
        const folder = $("mapping-folder").value;
        if (!/^[0-9A-F]+$/.test(uid) || !state.folders.some((item) => item.name === folder)) {
            errorMessage("Enter a hexadecimal card ID and choose an available folder.");
            return;
        }
        const previous = state.editingUid;
        mappingMutation(
            (revision) => api("/api/mappings", jsonRequest("POST", { uid, folder, revision, ...(previous ? { previous_uid: previous } : {}) })),
            () => {
                resetMappingForm();
                message(`Card ${uid} assigned to “${folder}”.`);
            }
        );
    });
    $("cancel-edit").addEventListener("click", resetMappingForm);
    $("default-folder").addEventListener("change", () => { state.defaultDirty = true; });
    $("default-form").addEventListener("submit", (event) => {
        event.preventDefault();
        const folder = $("default-folder").value;
        if (!state.folders.some((item) => item.name === folder)) {
            errorMessage("Choose an available folder for the default.");
            return;
        }
        mappingMutation(
            (revision) => api("/api/mappings", jsonRequest("POST", { uid: "DEFAULT", folder, revision })),
            () => {
                state.defaultDirty = false;
                message(`Default folder set to “${folder}”.`);
            }
        );
    });
    $("clear-default").addEventListener("click", () => askRemove("DEFAULT", state.defaultFolder));
    $("remove-form").addEventListener("submit", (event) => {
        event.preventDefault();
        const uid = state.removeUid;
        if (!uid) return;
        $("remove-dialog").close();
        mappingMutation(
            (revision) => api(`/api/mappings/${encodeURIComponent(uid)}`, { method: "DELETE", headers: { "X-Mapping-Revision": revision } }),
            () => {
                if (uid === "DEFAULT") state.defaultDirty = false;
                if (state.editingUid === uid) resetMappingForm();
                message(uid === "DEFAULT" ? "Default folder cleared." : `Assignment for ${uid} removed.`);
            }
        );
    });

    $("capture-button").addEventListener("click", async () => {
        if (state.captureBusy) return;
        state.captureBusy = true;
        renderReader();
        try {
            const data = await api("/api/reader/capture", { method: "POST" });
            if (data.request_id == null) throw new ApiError("The reader did not return a scan request ID. Refresh to check its status.");
            state.captureRequestId = data.request_id;
            state.capturePending = true;
            state.captureRequestedAt = Date.now();
            state.cancelRequestedAt = null;
            renderReader();
            await loadReader();
        } catch (error) {
            if (error.status !== 401) errorMessage(error.message);
        } finally {
            state.captureBusy = false;
            renderReader();
        }
    });
    $("cancel-capture").addEventListener("click", async () => {
        if (state.captureBusy || state.captureRequestId === null) return;
        state.captureBusy = true;
        renderReader();
        try {
            const previousUpdate = state.reader ? readerTimestamp(state.reader.updated_at) : NaN;
            await api("/api/reader/capture", jsonRequest("DELETE", { request_id: state.captureRequestId }));
            state.cancelRequestedAt = Number.isFinite(previousUpdate) ? previousUpdate : 0;
            message("Cancellation requested. Check the reader status for confirmation.");
            await loadReader();
        } catch (error) {
            if (error.status !== 401) errorMessage(error.message);
        } finally {
            state.captureBusy = false;
            renderReader();
        }
    });
    $("use-capture").addEventListener("click", () => {
        if (state.reader && isMatchingCapture(state.reader) && state.reader.capture_state === "captured") useUid(state.reader.capture_uid);
    });
    $("use-last").addEventListener("click", () => {
        if (state.reader) useUid(state.reader.last_uid);
    });

    if (!navigator.onLine) markConnection("browser", true);
    loadLibrary();
    loadMappings();
    const poll = async () => {
        await loadReader();
        window.setTimeout(poll, 2000);
    };
    poll();
})();
