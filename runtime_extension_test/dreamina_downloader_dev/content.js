// ==========================================
// 内容脚本：负责 UI 注入与拦截消息接收
// ==========================================

// 缓存拦截到的视频数据 (Key: 文件名/videoId/ID)
const interceptedVideos = new Map();
const SUPPORTED_HOSTNAMES = new Set(['dreamina.capcut.com', 'jimeng.jianying.com']);
const isSupportedHost = SUPPORTED_HOSTNAMES.has(window.location.hostname);
const CARD_SELECTOR = '[data-testid*="asset"], [data-testid*="work"], a[href*="/ai-tool/"], li, article';

if (!isSupportedHost) {
    console.debug('[Dreamina Downloader] Skip unsupported host:', window.location.hostname);
}

window.addEventListener('message', function(event) {
    if (!isSupportedHost) {
        return;
    }

    if (event.source !== window || !event.data || event.data.source !== 'dreamina-interceptor') {
        return;
    }
    
    if (event.data.type === 'VIDEO_INTERCEPTED') {
        const normalized = normalizeInterceptedPayload(event.data.payload);
        registerInterceptedVideo(normalized);
        // 捕获到数据后立即触发一次扫描
        injectButtons();
    }
});

const observer = new MutationObserver((mutations) => {
    let shouldScan = false;
    for (let m of mutations) {
        if (m.addedNodes.length > 0) {
            shouldScan = true;
            break;
        }
    }
    if (shouldScan) {
        injectButtons();
    }
});

function startObserver() {
    if (!isSupportedHost) {
        return;
    }

    // 观察 documentElement 是最稳妥的，它几乎永远不是 null
    const target = document.documentElement;
    if (!target) {
        requestAnimationFrame(startObserver);
        return;
    }
    
    try {
        observer.observe(target, { childList: true, subtree: true });
        console.log("[Dreamina Downloader] Content Script: Observer started.");
        setTimeout(injectButtons, 2000);
    } catch (e) {
        console.error("[Dreamina Downloader] Content Script: Failed to start observer:", e);
    }
}

// 启动
if (isSupportedHost) {
    if (document.readyState === 'complete' || document.readyState === 'interactive') {
        startObserver();
    } else {
        window.addEventListener('DOMContentLoaded', startObserver);
    }
}

function injectButtons() {
    if (!isSupportedHost) {
        return;
    }

    // 方案1：视频标签
    document.querySelectorAll('video').forEach(v => {
        const src = v.src || v.poster;
        if(src) checkAndInjectBySrc(v, src, v.parentElement);
    });

    // 方案2：图片卡片
    document.querySelectorAll('img').forEach(img => {
        checkAndInjectBySrc(img, img.src, img.closest('div')); 
    });
    
    // 方案3：背景图盒子
    document.querySelectorAll('div[style*="background-image"]').forEach(div => {
        const style = div.getAttribute('style');
        const match = style.match(/url\(['"]?(.*?)['"]?\)/);
        if (match && match[1]) {
            checkAndInjectBySrc(div, match[1], div);
        }
    });
}

function checkAndInjectBySrc(element, src, fallbackContainer) {
    if (!src || src.startsWith('data:') || src.includes('blob:')) return;
    
    try {
        const matchData = findMatchByUrl(src);

        if (matchData) {
            let container = findCardContainer(element, fallbackContainer);
            if (container) {
                addBtnToContainer(container, matchData.url, matchData.itemId || matchData.videoId || 'dreamina-video');
            }
        }
    } catch(e) {}
}

function normalizeInterceptedPayload(payload) {
    const normalized = {
        url: payload.url,
        videoId: payload.videoId || null,
        cover: payload.cover || null,
        coverUri: payload.coverUri || null,
        itemId: payload.itemId || null,
    };

    normalized.keys = Array.from(collectLookupKeys(normalized));
    return normalized;
}

function registerInterceptedVideo(data) {
    if (!data || !data.url) {
        return;
    }

    data.keys.forEach((key) => {
        interceptedVideos.set(key, data);
    });
}

function collectLookupKeys(data) {
    const keys = new Set();

    addNormalizedKey(keys, data.videoId);
    addNormalizedKey(keys, data.itemId);
    addKeysFromUrl(keys, data.cover);

    if (data.coverUri) {
        addNormalizedKey(keys, data.coverUri);
        const coverUriTail = data.coverUri.split('/').pop();
        addNormalizedKey(keys, coverUriTail);
    }

    return keys;
}

function findMatchByUrl(src) {
    for (const key of collectLookupKeys({ cover: src, coverUri: null, videoId: null, itemId: null })) {
        const match = interceptedVideos.get(key);
        if (match) {
            return match;
        }
    }

    return null;
}

function addKeysFromUrl(keys, rawUrl) {
    if (!rawUrl) {
        return;
    }

    try {
        const parsedUrl = new URL(rawUrl, window.location.href);
        const path = parsedUrl.pathname || '';
        const fileName = path.split('/').pop();
        addNormalizedKey(keys, rawUrl);
        addNormalizedKey(keys, path);
        addNormalizedKey(keys, fileName);

        if (fileName && fileName.includes('~')) {
            addNormalizedKey(keys, fileName.split('~')[0]);
        }

        const videoIdFromQuery = parsedUrl.searchParams.get('VideoID');
        addNormalizedKey(keys, videoIdFromQuery);
    } catch (e) {
        addNormalizedKey(keys, rawUrl);
    }
}

function addNormalizedKey(keys, value) {
    if (!value || typeof value !== 'string') {
        return;
    }

    const trimmed = value.trim();
    if (!trimmed) {
        return;
    }

    keys.add(trimmed);
}

function findCardContainer(element, fallbackContainer) {
    let container = element.closest(CARD_SELECTOR) || fallbackContainer || element.parentElement;
    let depth = 0;

    while (container && depth < 6) {
        const rect = container.getBoundingClientRect();
        if (rect.width >= 120 && rect.height >= 120) {
            return container;
        }
        container = container.parentElement;
        depth++;
    }

    return fallbackContainer || element.parentElement;
}

function addBtnToContainer(container, downloadUrl, filename="video") {
    if (container.querySelector('.dreamina-dl-btn')) return;
    if (!downloadUrl || !downloadUrl.startsWith('http')) return;

    if (getComputedStyle(container).position === 'static') {
        container.style.position = 'relative'; 
    }

    const btn = document.createElement('button');
    btn.className = 'dreamina-dl-btn';
    btn.type = 'button';
    btn.title = '无水印下载';
    btn.setAttribute('aria-label', '无水印下载');
    btn.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><path d="M12 5V14" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M8.5 11.5L12 15L15.5 11.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M5 18.5H19" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    
    btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        
        chrome.runtime.sendMessage({
            action: 'DOWNLOAD',
            url: downloadUrl,
            filename: `${filename}.mp4`
        });
        
        btn.classList.add('is-busy');
        setTimeout(() => { btn.classList.remove('is-busy'); }, 2000);
    });

    container.appendChild(btn);
}
