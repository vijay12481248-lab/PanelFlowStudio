import { mountPage } from "../../__tests__/pageHarness";
import React from "react";
import test from "node:test";
import assert from "node:assert/strict";
import { api } from "@panelflow/api-client";
import { ScriptDirectorScreen } from "../ScriptDirectorScreen";

const A = api as any;

const samplePackage = {
  package_id: "pkg_test_123",
  created_at: 1700000000,
  raw_user_input: {
    raw_copy: "Two hackers trapped in a glass submarine",
    target_format: "short_reel_vertical",
    genre: "cyberpunk",
    visual_style: "NEON_NOIR",
    target_duration_s: 30,
  },
  directorial_brief: {
    brief_id: "brief_test_123",
    title: "Neon Abyss",
    high_concept: "Two rival cyber-hackers trapped in a failing glass submarine.",
    dramatic_question: "Will they trust each other before the hull gives out?",
    theme: "Trust is a weapon.",
    target_format: "short_reel_vertical",
    genre: "CYBERPUNK_THRILLER",
    tone_and_mood: "Suffocating, electric tension.",
    visual_style: "Neon Noir with anamorphic flares.",
    color_palette: "Cyan, deep obsidian, emergency ruby.",
    aspect_ratio: "9:16",
    target_duration_s: 30,
    directorial_vision_statement: "Every frame must feel like the ocean is about to crush the lens.",
  },
  treatment: {
    title: "Neon Abyss",
    logline: "In the Mariana Trench, two enemies must share one breath.",
    dramatic_premise: "Two rival hackers trapped at 10,000 meters must share their last oxygen reserve.",
    theme_statement: "Isolation in a hyper-connected world.",
    characters: [
      {
        id: "val",
        name: "VAL",
        archetype: "Cynical Net-Runner",
        dramatic_want: "Escape the sinking submersible alive",
        internal_need: "Learn to trust another human being",
        fatal_flaw: "Paranoid hyper-independence",
        visual_signature: "Weathered neoprene pilot suit, chrome neural port along left jaw",
        voice_profile: "Rapid, hushed, cynical cadence",
        body_language_profile: "Flinch followed by iron glare, shallow chest rises",
      },
      {
        id: "kai",
        name: "KAI",
        archetype: "Corporate Defector",
        dramatic_want: "Purge the corporate ledger from the core",
        internal_need: "Redemption for past betrayal",
        fatal_flaw: "Martyr complex",
        visual_signature: "Reinforced black synth-leather coat, burn scars across right knuckle",
        voice_profile: "Measured, gravelly baritone",
        body_language_profile: "Clenched fists, deliberate slow movements",
      },
    ],
    beat_outlines: [
      {
        beat_number: 1,
        name: "Cold Pressure",
        dramatic_function: "Establish impending hull failure.",
        emotional_polarity: "Anxiety to dread.",
        action_summary: "Emergency red sirens flood the cockpit.",
      },
    ],
    setting_details: "Claustrophobic glass observation sphere 10,000 meters deep.",
    writers_artistic_statement: "Focus on the sensory friction between organic breath and cold steel.",
  },
  directorial_notes: {
    notes_id: "notes_test_123",
    overall_verdict: "approved_with_notes",
    strengths: ["Strong claustrophobic atmosphere."],
    weaknesses_to_address: ["Heighten the physical proximity."],
    visual_adjustments: "Shift to macro close-ups on sweaty temples.",
    actor_reaction_mandates: [
      {
        character_name: "VAL",
        scene_or_shot_ref: "Shot 1",
        facial_micro_expression: "Flinch followed by iron glare.",
        breath_and_chest: "Rapid, shallow chest rises.",
        body_posture_dynamics: "Tense spine pressed against glass.",
        emotional_subtext: "She knows they cannot both survive.",
      },
    ],
    pacing_guidelines: "Keep dialogue strictly under 10 words per beat.",
  },
  screenplay: {
    title: "NEON ABYSS",
    formatted_courier_text: "INT. COCKPIT - NIGHT\n\nRed emergency lights pulse against black water.\n\nVAL\n(whispering)\nThe hull is singing.",
    fountain_text: "INT. COCKPIT - NIGHT\n\nVAL\n(whispering)\nThe hull is singing.",
    scenes: [
      {
        scene_number: 1,
        slugline: "INT. GLASS SUBMERSIBLE - NIGHT",
        dramatic_intent: "Immediate existential dread.",
        actor_reaction_directives: [],
        dialogue_exchanges: [],
        formatted_courier_scene: "INT. GLASS SUBMERSIBLE - NIGHT\n\nRed klaxons flash.",
      },
    ],
    revision_log: ["Initial Polish", "Director Notes Integrated"],
  },
  shot_blueprint: [
    {
      shot_id: "SHOT_001",
      scene_number: 1,
      shot_number: 1,
      framing: "Extreme Close-Up",
      camera_angle: "Dutch Low Angle",
      camera_movement: "Static locked-off shot",
      lens_choice: "85mm Anamorphic T1.5",
      lighting_and_atmosphere: "Cyan bi-color rim with emergency ruby fill",
      subject_blocking: "Val leans against reinforced glass",
      dialogue_or_voiceover: "The hull is singing.",
      sound_effects: ["Distant metal groan", "Deep ocean hydrophone rumble"],
      music_accent: "Sub-bass pulse at 118 BPM",
      image_prompt: "photorealistic cinematic close-up of young woman pilot, cyan neon edge light, claustrophobic glass capsule",
      video_motion_prompt: "static locked-off camera, woman pilot gasps in panic as emergency strobe flashes",
      duration_seconds: 4.5,
      actor_model_reaction: {
        facial_micro_expression: "Widened pupils catching ruby reflection",
        breath_and_chest: "Sharp audible intake, chest frozen mid-breath",
        body_posture_dynamics: "Fingers white-knuckling console edge",
        emotional_subtext: "Realization that escape is impossible",
      },
    },
  ],
  collaboration_transcript: {
    session_id: "sess_test_123",
    turns: [
      {
        turn_number: 1,
        sender: "Prompt Director",
        recipient: "Creative Team",
        stage: "Technical Constraints Ingestion",
        summary: "Established technical bounding box for HiDream and FastH3.",
        content_payload: {},
      },
      {
        turn_number: 2,
        sender: "Director",
        recipient: "Scriptwriter",
        stage: "Directorial Brief",
        summary: "Issued high-concept vision and tone.",
        content_payload: {},
      },
      {
        turn_number: 3,
        sender: "Scriptwriter",
        recipient: "Director",
        stage: "Treatment & Casting",
        summary: "Developed narrative arc and character profiles.",
        content_payload: {},
      },
      {
        turn_number: 4,
        sender: "Director",
        recipient: "Scriptwriter",
        stage: "Directorial Notes",
        summary: "Choreographed actor micro-expressions.",
        content_payload: {},
      },
      {
        turn_number: 5,
        sender: "Scriptwriter",
        recipient: "Director",
        stage: "Screenplay Draft",
        summary: "Penned industry-format screenplay with revision log.",
        content_payload: {},
      },
      {
        turn_number: 6,
        sender: "Director",
        recipient: "Prompt Director",
        stage: "Cinematic Blueprint",
        summary: "Designed technical shot breakdown and camera specs.",
        content_payload: {},
      },
      {
        turn_number: 7,
        sender: "Prompt Director",
        recipient: "Pipeline",
        stage: "Resource Prompt Compilation",
        summary: "Compiled exact prompts for ComfyUI, FastH3, Kokoro, ACE-Step.",
        content_payload: {},
      },
    ],
  },
  executive_presentation_markdown: "# NEON ABYSS\n\nExecutive Pitch Deck.",
  compiled_bundle: {
    bundle_id: "bundle_test_123",
    audit_report: {
      total_shots: 1,
      total_duration_s: 30,
      pace_compliant: true,
      positive_framing_compliant: true,
      camera_drift_lock_compliant: true,
    },
    shots: [
      {
        shot_id: "shot_1",
        duration_seconds: 4.5,
        image: {
          workflow_id: "zimage_turbo",
          positive_prompt: "cinematic raw photograph, young woman pilot inside glass submarine",
          resolution: [768, 1344],
        },
        video: {
          engine_id: "fasth3",
          motion_prompt: "static locked-off camera, pilot gasps in panic as light flashes",
        },
        audio: {
          engine_id: "kokoro",
          voice_id: "af_heart",
          spoken_line: "The hull is singing.",
          word_count: 4,
          wps_pace: 0.89,
          is_pace_compliant: true,
        },
        music: {
          engine_id: "ace_step",
          prompt: "dark cinematic synthwave with sub-bass drone",
          bpm: 118,
          musical_key: "D Minor",
        },
        sfx: [
          {
            cue_name: "Hull Groan",
            prompt: "deep underwater metal stress groan",
          },
        ],
      },
    ],
  },
};

test("ScriptDirectorScreen mounts with initial copy input and sample prompts", async () => {
  const view = await mountPage(<ScriptDirectorScreen />);
  await view.settle();

  const text = view.document.body.textContent ?? "";
  assert.ok(text.includes("Scriptwriter & Director Studio"));
  assert.ok(text.includes("Autonomous 3-Tier Showrunner Studio"));
  assert.ok(text.includes("Run 3-Tier Collaboration"));

  // Verify sample prompt button populates textarea
  const sampleBtn = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("cybernetic"),
  );
  assert.ok(sampleBtn, "Sample prompt button with 'cybernetic' should exist");
  await view.click(sampleBtn!);
  await view.settle();

  const textarea = view.document.querySelector("textarea") as HTMLTextAreaElement;
  assert.ok(textarea.value.includes("bounty hunter"));

  await view.cleanup();
});

test("ScriptDirectorScreen triggers collaboration and renders all 5 output tabs", async () => {
  let collaborateCalled = false;
  A.scriptDirectorCollaborate = async (params: any) => {
    collaborateCalled = true;
    assert.ok(params.raw_copy.length > 0);
    return samplePackage;
  };

  const view = await mountPage(<ScriptDirectorScreen />);
  await view.settle();

  // Click sample button to populate copy
  const sampleBtn = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("cybernetic"),
  );
  assert.ok(sampleBtn, "Sample button should exist");
  await view.click(sampleBtn!);
  await view.settle();

  // Click the Run 3-Tier Collaboration button
  const buttons = [...view.document.querySelectorAll("button")];
  const runBtn = buttons.find((b) => b.textContent?.includes("Run 3-Tier Collaboration"));
  assert.ok(runBtn, "Run button should exist");
  assert.equal(runBtn!.disabled, false, "Run button should be enabled after choosing an idea");

  await view.click(runBtn!);
  await view.settle();

  assert.ok(collaborateCalled, "scriptDirectorCollaborate should have been called");

  const text = view.document.body.textContent ?? "";
  assert.ok(text.includes("Neon Abyss") || text.includes("NEON ABYSS"));
  assert.ok(text.includes("Screenplay (Courier)"));
  assert.ok(text.includes("Casting & Character Dossiers"));
  assert.ok(text.includes("Director's Shot Blueprint"));
  assert.ok(text.includes("Compiled Model Prompts"));
  assert.ok(text.includes("7-Turn Agent Collaboration"));

  // Check Casting tab
  const tabs = [...view.document.querySelectorAll("button")];
  const castingTab = tabs.find((b) => b.textContent?.includes("Casting & Character Dossiers"));
  assert.ok(castingTab);
  await view.click(castingTab!);
  await view.settle();

  const castingText = view.document.body.textContent ?? "";
  assert.ok(castingText.includes("VAL"));
  assert.ok(castingText.includes("KAI"));
  assert.ok(castingText.includes("Cynical Net-Runner"));

  // Check Compiled Prompts tab
  const compiledTab = [...view.document.querySelectorAll("button")].find((b) => b.textContent?.includes("Compiled Model Prompts"));
  assert.ok(compiledTab);
  await view.click(compiledTab!);
  await view.settle();

  const compiledText = view.document.body.textContent ?? "";
  assert.ok(compiledText.includes("zimage_turbo"));
  assert.ok(compiledText.includes("fasth3"));
  assert.ok(compiledText.includes("kokoro"));
  assert.ok(compiledText.includes("ACE-Step Instrumental Score"));

  await view.cleanup();
});

test("ScriptDirectorScreen handles Executive Producer Human-in-the-Loop session stepping", async () => {
  let startCalled = false;
  let advanceCalled = false;

  const mockSessionBrief = {
    session_id: "sess_prod_101",
    created_at: 1700000000,
    updated_at: 1700000001,
    current_gate: "brief",
    next_expected_action: "review_brief",
    raw_input: {
      raw_copy: "A retired cybernetic bounty hunter discovers rogue android",
      target_format: "cinematic_short_film",
      target_duration_s: 30,
    },
    constraints: {},
    brief: {
      brief_id: "brief_101",
      title: "The Neon Greenhouse",
      high_concept: "A bounty hunter discovers a rogue android saving extinct seeds.",
      dramatic_question: "Will he claim the bounty or preserve life?",
      theme: "Preservation vs Profit",
      target_format: "cinematic_short_film",
      genre: "cyberpunk",
      tone_and_mood: "Melancholic neon noir",
      visual_style: "Neon Noir",
      color_palette: "Emerald, deep obsidian, amber",
      aspect_ratio: "16:9",
      target_duration_s: 30,
      directorial_vision_statement: "Contrast organic green leaves with rusted titanium chrome.",
    },
    turns: [
      {
        turn_number: 1,
        sender: "prompt_director",
        recipient: "director",
        stage: "technical_constraints",
        summary: "Established constraints",
        content_payload: {},
      },
      {
        turn_number: 2,
        sender: "director",
        recipient: "executive_producer",
        stage: "directorial_brief",
        summary: "Pitched brief",
        content_payload: {},
      },
    ],
    producer_history: [],
    is_complete: false,
  };

  const mockSessionTreatment = {
    ...mockSessionBrief,
    current_gate: "treatment",
    treatment: {
      title: "The Neon Greenhouse",
      logline: "An old hunter must choose between his final pension and the last blooming orchid.",
      characters: [
        {
          id: "hunter",
          name: "CALLUM",
          archetype: "Weathered Enforcer",
          dramatic_want: "Retire with dignity",
          fatal_flaw: "Cynical emotional detachment",
          visual_signature: "Heavy trench coat over rusted cyber-arm",
        },
      ],
    },
  };

  A.startProducerSession = async (params: any) => {
    startCalled = true;
    return mockSessionBrief;
  };

  A.advanceProducerSession = async (sessionId: string, params: any) => {
    advanceCalled = true;
    assert.equal(sessionId, "sess_prod_101");
    assert.ok(params.producer_notes.includes("suffocating humidity"));
    return mockSessionTreatment;
  };

  const view = await mountPage(<ScriptDirectorScreen />);
  await view.settle();

  // Switch to Executive Producer Mode
  const modeBtn = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("Executive Producer"),
  );
  assert.ok(modeBtn, "Executive Producer Mode button should exist");
  await view.click(modeBtn!);
  await view.settle();

  // Populate prompt using Idea 1
  const sampleBtn = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("cybernetic"),
  );
  assert.ok(sampleBtn);
  await view.click(sampleBtn!);
  await view.settle();

  // Click Launch Executive Producer Session
  const launchBtn = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("Launch Executive Producer Session"),
  );
  assert.ok(launchBtn, "Launch button should exist in producer mode");
  await view.click(launchBtn!);
  await view.settle();

  assert.ok(startCalled, "startProducerSession should have been called");

  // Verify Producer Review Gate is rendered
  const gateText = view.document.body.textContent ?? "";
  assert.ok(gateText.includes("Executive Producer Review Gate"));
  assert.ok(gateText.includes("GATE: BRIEF"));
  assert.ok(gateText.includes("The Neon Greenhouse"));
  assert.ok(gateText.includes("Preservation vs Profit"));
  assert.ok(gateText.includes("Approve & Advance Gate"));

  // Type producer notes into the mandate textarea
  const textareas = [...view.document.querySelectorAll("textarea")];
  const mandateTextarea = textareas[textareas.length - 1];
  assert.ok(mandateTextarea, "Mandates textarea should exist");
  const win = view.document.defaultView!;
  Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype, "value")!.set!.call(
    mandateTextarea,
    "Focus on the suffocating humidity and dripping moisture.",
  );
  mandateTextarea.dispatchEvent(new win.Event("input", { bubbles: true }));
  await view.settle();

  // Click Approve & Advance Gate
  const advanceBtn = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("Approve & Advance Gate"),
  );
  assert.ok(advanceBtn);
  await view.click(advanceBtn!);
  await view.settle();

  assert.ok(advanceCalled, "advanceProducerSession should have been called with producer notes");

  const treatmentText = view.document.body.textContent ?? "";
  assert.ok(treatmentText.includes("GATE: TREATMENT"));
  assert.ok(treatmentText.includes("CALLUM"));
  assert.ok(treatmentText.includes("Weathered Enforcer"));

  await view.cleanup();
});

test("ScriptDirectorScreen generates 4-view character turnaround sheets and switches views", async () => {
  let turnaroundCalled = false;

  const mockTurnaroundPackage = {
    character_id: "val",
    character_name: "VAL",
    archetype: "Cynical Net-Runner",
    full_sheet_path: "/mock/val_full_turnaround.png",
    full_sheet_url: "/api/script-director/characters/val/sheet",
    views: {
      front: {
        view_name: "front",
        relative_angle_deg: 0,
        image_path: "/mock/val_front.png",
        image_url: "/api/script-director/characters/val/view/front",
        width: 384,
        height: 768,
      },
      three_quarter: {
        view_name: "three_quarter",
        relative_angle_deg: 45,
        image_path: "/mock/val_three_quarter.png",
        image_url: "/api/script-director/characters/val/view/three_quarter",
        width: 384,
        height: 768,
      },
      profile: {
        view_name: "profile",
        relative_angle_deg: 90,
        image_path: "/mock/val_profile.png",
        image_url: "/api/script-director/characters/val/view/profile",
        width: 384,
        height: 768,
      },
      back: {
        view_name: "back",
        relative_angle_deg: 180,
        image_path: "/mock/val_back.png",
        image_url: "/api/script-director/characters/val/view/back",
        width: 384,
        height: 768,
      },
    },
    positive_prompt: "Professional character turnaround model sheet of VAL...",
    negative_prompt: "",
    seed: 4242,
    workflow_id: "zimage_turbo",
    consistency_tags: ["char_val", "cynical_net_runner", "cyan_pilot_suit"],
    color_palette_swatches: ["#00F0FF", "#0B0B0C", "#FF3366"],
    created_at: 1700000000,
  };

  A.scriptDirectorCollaborate = async () => samplePackage;
  A.generateCharacterTurnaround = async (params: any) => {
    turnaroundCalled = true;
    assert.equal(params.character.id, "val");
    return mockTurnaroundPackage;
  };

  const view = await mountPage(<ScriptDirectorScreen />);
  await view.settle();

  // Populate prompt and run collaboration
  const sampleBtn = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("cybernetic"),
  );
  assert.ok(sampleBtn);
  await view.click(sampleBtn!);
  await view.settle();

  const runBtn = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("Run 3-Tier Collaboration"),
  );
  assert.ok(runBtn);
  await view.click(runBtn!);
  await view.settle();

  // Switch to Characters tab
  const castingTab = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.includes("Casting & Character Dossiers"),
  );
  assert.ok(castingTab);
  await view.click(castingTab!);
  await view.settle();

  const charText = view.document.body.textContent ?? "";
  assert.ok(charText.includes("Multi-Character Turnaround Model Sheets"));
  assert.ok(charText.includes("Generate All Turnaround Sheets"));

  // Find Generate Turnaround button for VAL
  const genButtons = [...view.document.querySelectorAll("button")].filter((b) =>
    b.textContent?.includes("Generate Turnaround"),
  );
  assert.ok(genButtons.length > 0, "Per-character Generate Turnaround button should exist");
  await view.click(genButtons[0]);
  await view.settle();

  assert.ok(turnaroundCalled, "generateCharacterTurnaround should have been called");

  // Verify turnaround sheet elements render
  const postGenText = view.document.body.textContent ?? "";
  assert.ok(postGenText.includes("4-View Orthographic Model Sheet"));
  assert.ok(postGenText.includes("All Views (4)"));
  assert.ok(postGenText.includes("Front 0°"));
  assert.ok(postGenText.includes("3/4 45°"));
  assert.ok(postGenText.includes("Profile 90°"));
  assert.ok(postGenText.includes("Back 180°"));
  assert.ok(postGenText.includes("Palette:"));
  assert.ok(postGenText.includes("char_val"));

  // Click Front 0° view pill
  const frontPill = [...view.document.querySelectorAll("button")].find((b) =>
    b.textContent?.trim() === "Front 0°",
  );
  assert.ok(frontPill, "Front 0° view filter pill should exist");
  await view.click(frontPill!);
  await view.settle();

  const img = view.document.querySelector("img[alt*='VAL front view']") as HTMLImageElement;
  assert.ok(img, "Front view crop image should be rendered");
  assert.ok(img.src.includes("/api/script-director/characters/val/view/front"));

  await view.cleanup();
});
