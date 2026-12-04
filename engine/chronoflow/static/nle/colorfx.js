/* ChronoFlow Color Looks & Fusion FX Preset Drawer
   Provides instant 1-click cinematic 3D LUT grades and Fusion FX shader presets
   directly inside ChronoFlow Video Studio with real-time WebGL/WebGPU preview and NVENC hardware export. */
(function (root) {
  'use strict';

  const LOOKS = [
    { key: 'Teal & Orange', label: 'Teal & Orange', badge: '🌅 Blockbuster', grad: 'linear-gradient(135deg, #0284c7 0%, #f97316 100%)', desc: 'Teal shadows & warm skin tones' },
    { key: 'Warm film', label: 'Warm 35mm Film', badge: '📽️ 35mm Gold', grad: 'linear-gradient(135deg, #b45309 0%, #fbbf24 100%)', desc: 'Kodak warmth with soft highlights' },
    { key: 'Cold night', label: 'Cold Night', badge: '🌃 Cyberpunk', grad: 'linear-gradient(135deg, #0f172a 0%, #06b6d4 100%)', desc: 'Cool teal shadows & neon pop' },
    { key: 'Bleach bypass', label: 'Bleach Bypass', badge: '🎬 Gritty War', grad: 'linear-gradient(135deg, #374151 0%, #9ca3af 100%)', desc: 'Silver-halide high contrast desat' },
    { key: 'Faded matte', label: 'Faded Matte', badge: '🌫️ Indie Matte', grad: 'linear-gradient(135deg, #475569 0%, #cbd5e1 100%)', desc: 'Lifted indie blacks & soft roll-off' },
    { key: 'Vivid pop', label: 'Vivid Pop', badge: '🌈 Vivid Pop', grad: 'linear-gradient(135deg, #ec4899 0%, #8b5cf6 50%, #3b82f6 100%)', desc: 'Punchy commercial color saturation' },
    { key: 'Noir', label: 'Monochrome Noir', badge: '🖤 Deep Noir', grad: 'linear-gradient(135deg, #000000 0%, #e2e8f0 100%)', desc: 'Deep dramatic black & white' },
    { key: 'Vintage Sepia', label: 'Vintage Sepia', badge: '🏜️ Sepia Tint', grad: 'linear-gradient(135deg, #451a03 0%, #d97706 100%)', desc: 'Warm archival historic tone' },
  ];

  const FX_PRESETS = [
    { key: 'vhs_retro', label: 'Retro VHS Tape', icon: '📺', badge: 'VHS Glitch', desc: '80s tape scanlines, soft glow & grain' },
    { key: 'film_grain_35mm', label: '35mm Film Grain', icon: '🎞️', badge: 'Kodak Grain', desc: 'Authentic 35mm motion picture grain' },
    { key: 'dreamy_bloom', label: 'Dreamy Lens Bloom', icon: '🌟', badge: 'Diffusion', desc: 'Anamorphic highlight diffusion haze' },
    { key: 'cyberpunk_neon', label: 'Cyberpunk Neon', icon: '⚡', badge: 'Neon Punch', desc: 'Electric saturated neon & vignette' },
    { key: 'anamorphic_vignette', label: 'Anamorphic Letterbox', icon: '🎯', badge: '2.39:1 Frame', desc: 'Widescreen letterbox edge shadow' },
    { key: 'action_impact', label: 'Impact Shake & Flash', icon: '💥', badge: 'Camera Shake', desc: 'Dynamic camera jolt for action hits' },
    { key: 'face_blur', label: 'Targeted Region Blur', icon: '👤', badge: 'Face Mask', desc: 'Feathered oval mask for privacy' },
    { key: 'chroma_key', label: 'DeltaKeyer Green Screen', icon: '🟩', badge: 'Chroma Key', desc: 'Clean green screen key with despill' },
    { key: 'cinematic_title', label: 'Volumetric Title Glow', icon: '🏷️', badge: '3D Title', desc: 'Glowing cinematic title text overlay' },
  ];

  let currentTab = 'looks';
  let currentStrength = 1.0;
  let mounted = false;

  function targetClip() {
    if (!window.NLE) return null;
    let c = window.NLE.selectedClip ? window.NLE.selectedClip() : null;
    if (!c && window.NLE.clipAtPlayhead) {
      const loc = window.NLE.clipAtPlayhead();
      c = loc ? loc.clip : null;
    }
    if (!c && window.NLE.tl && window.NLE.tl.clips && window.NLE.tl.clips.length) {
      c = window.NLE.tl.clips[0];
    }
    return c;
  }

  function setTab(tab) {
    currentTab = tab;
    const btnLooks = document.getElementById('btnTabLooks');
    const btnFx = document.getElementById('btnTabFx');
    const pLooks = document.getElementById('cfLooksGallery');
    const pFx = document.getElementById('cfFxGallery');
    const cLooks = document.getElementById('cfLooksControls');
    const cFx = document.getElementById('cfFxControls');
    const help = document.getElementById('cfColorFxHelp');

    if (btnLooks) btnLooks.classList.toggle('on', tab === 'looks');
    if (btnFx) btnFx.classList.toggle('on', tab === 'fx');
    if (pLooks) pLooks.style.display = tab === 'looks' ? 'grid' : 'none';
    if (pFx) pFx.style.display = tab === 'fx' ? 'grid' : 'none';
    if (cLooks) cLooks.style.display = tab === 'looks' ? 'block' : 'none';
    if (cFx) cFx.style.display = tab === 'fx' ? 'block' : 'none';

    if (help) {
      help.textContent = tab === 'looks'
        ? '1-click cinematic color grade for selected clip with real-time 3D LUT bake.'
        : '1-click Fusion VFX shader effect for selected clip with NVENC bake.';
    }
    update();
  }

  function applyLook(lookName, strength = currentStrength) {
    const c = targetClip();
    if (!c) {
      if (window.NLE && window.NLE.status) window.NLE.status('Please select or add a clip on the timeline first.');
      return;
    }
    if (!window.NLEColor || !window.NLEColor.applyLook) return;

    if (window.NLE && window.NLE.edit) {
      window.NLE.edit(() => {
        window.NLEColor.applyLook(c, lookName, strength);
      });
    } else {
      window.NLEColor.applyLook(c, lookName, strength);
    }
    if (window.NLE && window.NLE.status) {
      window.NLE.status(`🎨 Applied Look "${lookName}" (${Math.round(strength * 100)}%) to ${c.label || c.id}`);
    }
    update();
  }

  function applyLookToAll(strength = currentStrength) {
    const c = targetClip();
    const lookName = (c && c.gradeLook) ? c.gradeLook : 'Teal & Orange';
    if (!window.NLE || !window.NLE.tl || !window.NLE.tl.clips.length) return;
    if (!window.NLEColor || !window.NLEColor.applyLook) return;

    window.NLE.edit(() => {
      window.NLE.tl.clips.forEach((cl) => {
        window.NLEColor.applyLook(cl, lookName, strength);
      });
    });
    if (window.NLE.status) {
      window.NLE.status(`🎨 Applied Look "${lookName}" to all ${window.NLE.tl.clips.length} timeline clips!`);
    }
    update();
  }

  function clearLook() {
    const c = targetClip();
    if (!c) return;
    if (!window.NLEColor || !window.NLEColor.clearGrade) return;

    if (window.NLE && window.NLE.edit) {
      window.NLE.edit(() => {
        window.NLEColor.clearGrade(c);
      });
    } else {
      window.NLEColor.clearGrade(c);
    }
    if (window.NLE && window.NLE.status) {
      window.NLE.status(`Cleared Color Grade on ${c.label || c.id}`);
    }
    update();
  }

  function applyFx(presetKey) {
    const c = targetClip();
    if (!c) {
      if (window.NLE && window.NLE.status) window.NLE.status('Please select or add a clip on the timeline first.');
      return;
    }
    if (!window.NLEFusionGraph) return;

    if (window.NLE && window.NLE.edit) {
      window.NLE.edit(() => {
        const g = window.NLEFusionGraph.newGraph();
        window.NLEFusionGraph.applyPreset(g, presetKey);
        c.fusion = g;
        c.fusionPreset = presetKey;
      });
    }
    const def = FX_PRESETS.find((x) => x.key === presetKey);
    const name = def ? def.label : presetKey;
    if (window.NLE && window.NLE.status) {
      window.NLE.status(`✨ Applied Fusion FX "${name}" to ${c.label || c.id}`);
    }
    update();
  }

  function clearFx() {
    const c = targetClip();
    if (!c) return;
    if (window.NLE && window.NLE.edit) {
      window.NLE.edit(() => {
        c.fusion = null;
        delete c.fusionPreset;
      });
    }
    if (window.NLE && window.NLE.status) {
      window.NLE.status(`Cleared Fusion FX on ${c.label || c.id}`);
    }
    update();
  }

  function openDrawer() {
    if (typeof window.switchResolvePage === 'function') {
      window.switchResolvePage('edit');
    }
    const card = document.getElementById('cfColorFxCard');
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      card.classList.add('highlight-glow');
      setTimeout(() => card.classList.remove('highlight-glow'), 1200);
    }
  }

  function update() {
    const c = targetClip();
    const clipBadge = document.getElementById('cfColorFxClipBadge');
    if (clipBadge) {
      if (c) {
        clipBadge.textContent = c.label || c.id || 'Clip';
        clipBadge.title = `Current selected clip: ${c.label || c.id}`;
        clipBadge.style.display = 'inline-block';
      } else {
        clipBadge.textContent = 'No clip';
        clipBadge.title = 'No clip selected';
      }
    }

    // Update Look cards active state
    const activeLook = c ? c.gradeLook : null;
    document.querySelectorAll('.cf-preset-card[data-look]').forEach((card) => {
      card.classList.toggle('active', card.dataset.look === activeLook);
    });

    // Update Fusion FX cards active state
    const activeFx = c ? c.fusionPreset : null;
    document.querySelectorAll('.cf-preset-card[data-fx]').forEach((card) => {
      card.classList.toggle('active', card.dataset.fx === activeFx);
    });

    // Update Strength Slider
    const str = (c && c.gradeStrength != null) ? c.gradeStrength : currentStrength;
    const sInput = document.getElementById('cfGradeStrength');
    const sVal = document.getElementById('cfGradeStrengthVal');
    if (sInput && document.activeElement !== sInput) {
      sInput.value = Math.round(str * 100);
    }
    if (sVal) {
      sVal.textContent = `${Math.round(str * 100)}%`;
    }
  }

  function mount() {
    if (mounted) return;
    const gLooks = document.getElementById('cfLooksGallery');
    const gFx = document.getElementById('cfFxGallery');
    if (!gLooks || !gFx) return;

    // Render Looks Grid
    gLooks.innerHTML = LOOKS.map((item) => `
      <div class="cf-preset-card" data-look="${item.key}" title="${item.label}: ${item.desc}">
        <div class="cf-preset-thumb" style="background:${item.grad};">
          <span class="cf-thumb-badge">${item.badge}</span>
        </div>
        <div class="cf-preset-info">
          <div class="cf-preset-title">${item.label}</div>
          <div class="cf-preset-desc">${item.desc}</div>
        </div>
      </div>
    `).join('');

    // Render Fusion FX Grid
    gFx.innerHTML = FX_PRESETS.map((item) => `
      <div class="cf-preset-card" data-fx="${item.key}" title="${item.label}: ${item.desc}">
        <div class="cf-preset-thumb fx-thumb">
          <span class="cf-fx-icon">${item.icon}</span>
          <span class="cf-thumb-badge">${item.badge}</span>
        </div>
        <div class="cf-preset-info">
          <div class="cf-preset-title">${item.label}</div>
          <div class="cf-preset-desc">${item.desc}</div>
        </div>
      </div>
    `).join('');

    // Bind Look clicks
    gLooks.querySelectorAll('.cf-preset-card[data-look]').forEach((card) => {
      card.onclick = () => {
        const lookKey = card.dataset.look;
        applyLook(lookKey);
      };
    });

    // Bind FX clicks
    gFx.querySelectorAll('.cf-preset-card[data-fx]').forEach((card) => {
      card.onclick = () => {
        const fxKey = card.dataset.fx;
        applyFx(fxKey);
      };
    });

    // Bind Controls
    const sInput = document.getElementById('cfGradeStrength');
    const sVal = document.getElementById('cfGradeStrengthVal');
    if (sInput) {
      sInput.oninput = () => {
        const pct = +sInput.value;
        currentStrength = pct / 100;
        if (sVal) sVal.textContent = `${pct}%`;
        const c = targetClip();
        if (c && c.gradeLook) {
          applyLook(c.gradeLook, currentStrength);
        }
      };
    }

    const btnAll = document.getElementById('btnGradeAll');
    if (btnAll) btnAll.onclick = () => applyLookToAll(currentStrength);

    const btnClearGrade = document.getElementById('btnGradeClear');
    if (btnClearGrade) btnClearGrade.onclick = () => clearLook();

    const btnClearFx = document.getElementById('btnFxClear');
    if (btnClearFx) btnClearFx.onclick = () => clearFx();

    const cubeInput = document.getElementById('cfCubeInput');
    if (cubeInput) {
      cubeInput.onchange = (e) => {
        const file = e.target.files && e.target.files[0];
        if (file && window.NLEColor && window.NLEColor.importCube) {
          window.NLEColor.importCube(file).then(() => {
            update();
          });
        }
      };
    }

    if (window.NLE) {
      window.NLE.on('select', () => update());
      window.NLE.on('time', () => update());
      window.NLE.on('render', () => update());
    }

    mounted = true;
    update();
  }

  const api = {
    mount,
    setTab,
    applyLook,
    applyLookToAll,
    clearLook,
    applyFx,
    clearFx,
    openDrawer,
    update,
    get LOOKS() { return LOOKS; },
    get FX_PRESETS() { return FX_PRESETS; },
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.NLEColorFX = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
