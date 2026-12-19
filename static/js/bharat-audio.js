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
  let rate = 1.0;
  let isPaused = false;
  let activeUtterance = null;
  let speakTimer = null;

  function resolveLang(explicitLang) {
    const raw = (explicitLang || document.documentElement.lang || 'en').toLowerCase();
    return raw.startsWith('hi') ? 'hi' : 'en';
  }

  function pickVoiceForLang(lang) {
    if (!synth || typeof synth.getVoices !== 'function') return null;
    const voices = synth.getVoices() || [];
    if (lang === 'hi') {
      return (
        voices.find((v) => /^hi[-_]IN$/i.test(v.lang)) ||
        voices.find((v) => /^hi/i.test(v.lang)) ||
        null
      );
    }
    return (
      voices.find((v) => /^en[-_]IN$/i.test(v.lang)) ||
      voices.find((v) => /^en/i.test(v.lang)) ||
      null
    );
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
    if (synth && (synth.speaking || synth.pending)) {
      synth.cancel();
      return true;
    }
    return false;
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

  function speakCurrent() {
    if (index >= queue.length) {
      closeDock();
      return;
    }

    const hadActive = clearSpeech();
    isPaused = false;
    const item = queue[index];

    if (dock) dock.classList.add('open');
    if (titleEl) titleEl.textContent = item.title || 'Bharat News Audio';
    if (playPauseBtn) playPauseBtn.textContent = 'Pause';
    syncNavButtons();

    if (!synth || typeof window.SpeechSynthesisUtterance !== 'function') {
      updateStatusText('Speech synthesis is unavailable in this browser.');
      return;
    }

    const itemLang = resolveLang(item.lang);
    const bcp47 = itemLang === 'hi' ? 'hi-IN' : 'en-IN';
    const langTag = itemLang === 'hi' ? 'हिन्दी' : 'EN';
    const prefix = queue.length > 1
      ? `Briefing ${index + 1}/${queue.length} • ${langTag} • ${rate}x`
      : `Playing • ${langTag} • ${rate}x`;
    updateStatusText(prefix);

    const startSpeak = function () {
      const startedAt = Date.now();
      const utter = new SpeechSynthesisUtterance(item.text || item.title || '');
      const voice = pickVoiceForLang(itemLang);
      if (voice) {
        utter.voice = voice;
        utter.lang = voice.lang;
      } else {
        utter.lang = bcp47;
      }
      utter.rate = rate;

      utter.onend = function () {
        if (activeUtterance !== utter) return;
        const elapsed = Date.now() - startedAt;
        // If browser lacks OS TTS voices and resolves immediately (<250ms), do not skip the entire queue
        if (elapsed < 250) {
          updateStatusText(
            queue.length > 1
              ? `Briefing ${index + 1} of ${queue.length} • ${langTag} • Voice unavailable (use Next/Prev)`
              : `${langTag} • Voice unavailable in this browser`
          );
          if (playPauseBtn) playPauseBtn.textContent = 'Replay';
          return;
        }
        if (index + 1 < queue.length) {
          index += 1;
          speakCurrent();
        } else {
          updateStatusText('Finished');
          if (playPauseBtn) playPauseBtn.textContent = 'Replay';
        }
      };

      utter.onerror = function (ev) {
        if (activeUtterance !== utter) return;
        if (ev && (ev.error === 'interrupted' || ev.error === 'canceled')) return;
        updateStatusText(`${langTag} • Audio playback unavailable`);
        if (playPauseBtn) playPauseBtn.textContent = 'Retry';
      };

      activeUtterance = utter;
      synth.speak(utter);
    };

    if (hadActive) {
      speakTimer = setTimeout(startSpeak, 50);
    } else {
      startSpeak();
    }
  }

  function closeDock() {
    clearSpeech();
    queue = [];
    index = 0;
    isPaused = false;
    if (dock) dock.classList.remove('open');
  }

  window.BharatAudio = {
    playSingle: function (title, text, lang) {
      queue = [{ title: title, text: text, lang: resolveLang(lang) }];
      index = 0;
      speakCurrent();
    },
    playQueue: function (items, startIndex, fallbackLang) {
      if (!items || !items.length) return;
      queue = items.map(function (it) {
        return {
          title: it.title,
          text: it.text,
          lang: resolveLang(it.lang || fallbackLang),
        };
      });
      index = startIndex || 0;
      speakCurrent();
    },
    stop: closeDock,
  };

  // Delegated click handler so buttons work regardless of script order or HTMX swaps
  document.addEventListener('click', function (e) {
    const dailyBtn = e.target.closest('#playDailyBriefingBtn');
    if (dailyBtn) {
      const dataEl = document.getElementById('dailyBriefingData');
      if (!dataEl) return;
      try {
        const items = JSON.parse(dataEl.textContent || '[]');
        window.BharatAudio.playQueue(items, 0);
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
        updateStatusText(
          queue.length > 1
            ? `Briefing ${index + 1} of ${queue.length} • ${rate}x`
            : `Playing • ${rate}x`
        );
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

  if (synth && typeof synth.onvoiceschanged !== 'undefined') {
    synth.onvoiceschanged = function () {
      synth.getVoices();
    };
  }

  window.addEventListener('beforeunload', function () {
    clearSpeech();
  });
})();
