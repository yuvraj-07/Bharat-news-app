(function () {
  const synth = window.speechSynthesis || null;
  const dock = document.getElementById('audioDock');
  const titleEl = document.getElementById('audioDockTitle');
  const statusEl = document.getElementById('audioDockStatus');
  const prevBtn = document.getElementById('audioPrevBtn');
  const playPauseBtn = document.getElementById('audioPlayPauseBtn');
  const nextBtn = document.getElementById('audioNextBtn');
  const rateBtn = document.getElementById('audioRateBtn');
  const stopBtn = document.getElementById('audioStopBtn');

  let queue = [];
  let index = 0;
  let chunks = [];
  let chunkIndex = 0;
  let rate = 1.0;
  let isPaused = false;
  let activeUtterance = null;
  let speakTimer = null;
  let activeTriggerEl = null;

  function resolveLang(explicitLang) {
    const raw = (explicitLang || document.documentElement.lang || 'en').toLowerCase();
    return raw.startsWith('hi') ? 'hi' : 'en';
  }

  function pickVoiceForLang(lang) {
    if (!synth || typeof synth.getVoices !== 'function') return null;
    const voices = synth.getVoices() || [];
    if (!voices.length) return null;

    if (lang === 'hi') {
      return (
        voices.find((v) => /^hi[-_]IN$/i.test(v.lang)) ||
        voices.find((v) => /^hi/i.test(v.lang)) ||
        null
      );
    }
    return (
      voices.find((v) => /^en[-_]IN$/i.test(v.lang)) ||
      voices.find((v) => /^en[-_]GB$/i.test(v.lang)) ||
      voices.find((v) => /^en[-_]US$/i.test(v.lang)) ||
      voices.find((v) => /^en/i.test(v.lang)) ||
      null
    );
  }

  function splitSpeechChunks(rawText, maxLen) {
    const limit = maxLen || 200;
    const normalized = String(rawText || '').replace(/\s+/g, ' ').trim();
    if (!normalized) return [];
    if (normalized.length <= limit) return [normalized];

    const sentences = normalized.split(/(?<=[.!?।])\s+/);
    const out = [];
    let current = '';

    function flushCurrent() {
      if (current) {
        out.push(current);
        current = '';
      }
    }

    function pushLongSegment(seg) {
      const words = seg.split(' ');
      for (let i = 0; i < words.length; i += 1) {
        const word = words[i];
        if (!word) continue;
        if (current && current.length + 1 + word.length > limit) {
          flushCurrent();
        }
        current = current ? `${current} ${word}` : word;
      }
    }

    for (let i = 0; i < sentences.length; i += 1) {
      const sentence = sentences[i].trim();
      if (!sentence) continue;
      if (sentence.length > limit) {
        flushCurrent();
        pushLongSegment(sentence);
        continue;
      }
      if (current && current.length + 1 + sentence.length > limit) {
        flushCurrent();
      }
      current = current ? `${current} ${sentence}` : sentence;
    }
    flushCurrent();
    return out;
  }

  function clearTriggerHighlight() {
    if (activeTriggerEl && document.body.contains(activeTriggerEl)) {
      activeTriggerEl.classList.remove('is-playing');
      activeTriggerEl.setAttribute('aria-pressed', 'false');
    }
    activeTriggerEl = null;
  }

  function setTriggerHighlight(el) {
    clearTriggerHighlight();
    if (el && document.body.contains(el)) {
      activeTriggerEl = el;
      activeTriggerEl.classList.add('is-playing');
      activeTriggerEl.setAttribute('aria-pressed', 'true');
    }
  }

  function clearSpeech() {
    if (speakTimer) {
      clearTimeout(speakTimer);
      speakTimer = null;
    }
    if (activeUtterance) {
      activeUtterance.onend = null;
      activeUtterance.onerror = null;
      activeUtterance = null;
    }
    if (synth && (synth.speaking || synth.pending || synth.paused)) {
      synth.cancel();
      return true;
    }
    return false;
  }

  function formatPlayingStatus(lang) {
    const langTag = resolveLang(lang) === 'hi' ? 'हिन्दी' : 'EN';
    return queue.length > 1
      ? `Briefing ${index + 1}/${queue.length} • ${langTag} • ${rate}x`
      : `Playing • ${langTag} • ${rate}x`;
  }

  function updateStatusText(msg) {
    if (statusEl) statusEl.textContent = msg;
  }

  function syncNavButtons() {
    const isMulti = queue.length > 1;
    if (prevBtn) {
      prevBtn.style.display = isMulti ? 'inline-block' : 'none';
      prevBtn.disabled = index <= 0;
      prevBtn.style.opacity = index <= 0 ? '0.45' : '1';
    }
    if (nextBtn) {
      nextBtn.style.display = isMulti ? 'inline-block' : 'none';
      nextBtn.disabled = index >= queue.length - 1;
      nextBtn.style.opacity = index >= queue.length - 1 ? '0.45' : '1';
    }
  }

  function speakActiveChunk() {
    if (index >= queue.length) {
      closeDock();
      return;
    }
    const item = queue[index];
    const itemLang = resolveLang(item.lang);
    const langTag = itemLang === 'hi' ? 'हिन्दी' : 'EN';
    const chunkText = chunks[chunkIndex] || item.title || '';
    const startedAt = Date.now();
    const utter = new SpeechSynthesisUtterance(chunkText);
    const voice = pickVoiceForLang(itemLang);

    if (voice) {
      utter.voice = voice;
      utter.lang = voice.lang;
    } else {
      utter.lang = itemLang === 'hi' ? 'hi-IN' : 'en-US';
    }
    utter.rate = rate;

    utter.onend = function () {
      if (activeUtterance !== utter) return;
      const elapsed = Date.now() - startedAt;
      // Guard against browsers without OS voices that silently complete immediately on first chunk
      if (chunkIndex === 0 && elapsed < 180 && chunkText.length > 20) {
        updateStatusText(
          queue.length > 1
            ? `Briefing ${index + 1} of ${queue.length} • ${langTag} • Voice unavailable (use Next/Prev)`
            : `${langTag} • Voice unavailable in this browser`
        );
        if (playPauseBtn) playPauseBtn.textContent = 'Replay';
        clearTriggerHighlight();
        return;
      }

      if (chunkIndex + 1 < chunks.length) {
        chunkIndex += 1;
        speakActiveChunk();
        return;
      }

      if (index + 1 < queue.length) {
        index += 1;
        speakCurrent();
      } else {
        updateStatusText('Finished');
        if (playPauseBtn) playPauseBtn.textContent = 'Replay';
        clearTriggerHighlight();
      }
    };

    utter.onerror = function (ev) {
      if (activeUtterance !== utter) return;
      if (ev && (ev.error === 'interrupted' || ev.error === 'canceled')) return;
      updateStatusText(`${langTag} • Audio playback unavailable`);
      if (playPauseBtn) playPauseBtn.textContent = 'Retry';
      clearTriggerHighlight();
    };

    activeUtterance = utter;
    if (typeof synth.resume === 'function') {
      synth.resume();
    }
    synth.speak(utter);
  }

  function speakCurrent() {
    if (index >= queue.length) {
      closeDock();
      return;
    }

    const hadActive = clearSpeech();
    isPaused = false;
    const item = queue[index];
    chunks = splitSpeechChunks(item.text || item.title || '', 200);
    if (!chunks.length) {
      chunks = [item.title || 'Bharat News'];
    }
    chunkIndex = 0;

    if (dock) dock.classList.add('open');
    if (titleEl) titleEl.textContent = item.title || 'Bharat News Audio';
    if (playPauseBtn) playPauseBtn.textContent = 'Pause';
    syncNavButtons();

    if (!synth || typeof window.SpeechSynthesisUtterance !== 'function') {
      updateStatusText('Speech synthesis is unavailable in this browser.');
      clearTriggerHighlight();
      return;
    }

    updateStatusText(formatPlayingStatus(item.lang));

    // Invoke speech synchronously when idle to preserve browser user-gesture activation
    if (hadActive) {
      speakTimer = setTimeout(speakActiveChunk, 50);
    } else {
      speakActiveChunk();
    }
  }

  function closeDock() {
    clearSpeech();
    clearTriggerHighlight();
    queue = [];
    chunks = [];
    index = 0;
    chunkIndex = 0;
    isPaused = false;
    if (dock) dock.classList.remove('open');
  }

  function readJsonScript(id) {
    const el = document.getElementById(id);
    if (!el) return null;
    return JSON.parse(el.textContent || 'null');
  }

  window.BharatAudio = {
    playSingle: function (title, text, lang, triggerEl) {
      queue = [{ title: title, text: text, lang: resolveLang(lang) }];
      index = 0;
      setTriggerHighlight(triggerEl);
      speakCurrent();
    },
    playQueue: function (items, startIndex, fallbackLang, triggerEl) {
      if (!items || !items.length) return;
      queue = items.map(function (it) {
        return {
          title: it.title,
          text: it.text,
          lang: resolveLang(it.lang || fallbackLang),
        };
      });
      index = startIndex || 0;
      setTriggerHighlight(triggerEl);
      speakCurrent();
    },
    stop: closeDock,
  };

  // Unified delegated listener so all buttons work with defer scripts and HTMX swaps
  document.addEventListener('click', function (e) {
    const articleBtn = e.target.closest('#listenArticleBtn');
    if (articleBtn) {
      try {
        const data = readJsonScript('articleAudioData');
        if (data && (data.text || data.title)) {
          window.BharatAudio.playSingle(data.title, data.text, data.lang, articleBtn);
          return;
        }
      } catch (_err) {
        updateStatusText('Could not load story audio.');
        return;
      }
      const fallbackTitle = (document.querySelector('.article-card h1') || {}).textContent || document.title;
      const fallbackBody = (document.getElementById('articleContent') || {}).innerText || fallbackTitle;
      window.BharatAudio.playSingle(fallbackTitle, fallbackBody, document.documentElement.lang, articleBtn);
      return;
    }

    const briefListenBtn = e.target.closest('#briefDeck .brief-listen-btn');
    if (briefListenBtn) {
      window.BharatAudio.playSingle(
        briefListenBtn.dataset.title,
        briefListenBtn.dataset.text,
        briefListenBtn.dataset.lang,
        briefListenBtn
      );
      return;
    }

    const briefsQueueBtn = e.target.closest('#playBriefsQueueBtn');
    if (briefsQueueBtn) {
      const cards = Array.from(document.querySelectorAll('#briefDeck .brief-card'));
      const activeIdx = Math.max(0, cards.findIndex(function (c) { return c.classList.contains('active'); }));
      const items = Array.from(document.querySelectorAll('#briefDeck .brief-listen-btn')).map(function (b) {
        return { title: b.dataset.title, text: b.dataset.text, lang: b.dataset.lang };
      });
      window.BharatAudio.playQueue(items, activeIdx, document.documentElement.lang, briefsQueueBtn);
      return;
    }

    const dailyBtn = e.target.closest('#playDailyBriefingBtn');
    if (dailyBtn) {
      try {
        const items = readJsonScript('dailyBriefingData') || [];
        window.BharatAudio.playQueue(items, 0, document.documentElement.lang, dailyBtn);
      } catch (_err) {
        updateStatusText('Could not load briefing queue.');
      }
    }
  });

  if (prevBtn) {
    prevBtn.addEventListener('click', function () {
      if (index > 0) {
        index -= 1;
        speakCurrent();
      }
    });
  }

  if (playPauseBtn) {
    playPauseBtn.addEventListener('click', function () {
      if (!synth || !queue.length) return;
      if (synth.speaking && !isPaused) {
        synth.pause();
        isPaused = true;
        playPauseBtn.textContent = 'Resume';
        updateStatusText('Paused');
      } else if (isPaused) {
        synth.resume();
        isPaused = false;
        playPauseBtn.textContent = 'Pause';
        updateStatusText(formatPlayingStatus(queue[index].lang));
      } else {
        speakCurrent();
      }
    });
  }

  if (nextBtn) {
    nextBtn.addEventListener('click', function () {
      if (index + 1 < queue.length) {
        index += 1;
        speakCurrent();
      }
    });
  }

  if (rateBtn) {
    const rates = [1.0, 1.25, 1.5];
    rateBtn.addEventListener('click', function () {
      const nextIdx = (rates.indexOf(rate) + 1) % rates.length;
      rate = rates[nextIdx];
      rateBtn.textContent = `${rate}x`;
      if (queue.length) speakCurrent();
    });
  }

  if (stopBtn) {
    stopBtn.addEventListener('click', closeDock);
  }

  if (synth && typeof synth.getVoices === 'function') {
    synth.getVoices();
    if (typeof synth.addEventListener === 'function') {
      synth.addEventListener('voiceschanged', function () {
        synth.getVoices();
      });
    } else if (typeof synth.onvoiceschanged !== 'undefined') {
      synth.onvoiceschanged = function () {
        synth.getVoices();
      };
    }
  }

  window.addEventListener('beforeunload', function () {
    clearSpeech();
  });
})();
