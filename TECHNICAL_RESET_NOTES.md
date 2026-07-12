# Technical Reset Notes

## 1. Why Start Over

This repository contains a system that already shows signs of a meaningful cognitive loop:

- continuous reasoning
- internal state transitions
- memory and recall attempts
- sleep / consolidation phases
- telemetry and observation tooling

The strongest current limitation is not the cognitive loop itself, but the absence of a convincing environment.

Without a real environment, the system can simulate cognition, but it cannot become operationally "alive" because it has no stable world to sense, influence, and adapt to over time.

This means the next phase should not start from "more prompts" or "more thoughts", but from a cleaner technical definition of embodiment, environment, feedback, and survival constraints.

## 2. Core Idea

Natural cognitive systems and engineered systems may have very different structure, but still share a functional principle.

Analogy:

- a bird flies through biological embodiment
- an airplane flies through engineered embodiment

They are structurally different, but they both satisfy the functional requirements of flight.

The same principle likely applies here:

- natural cognition does not need to be copied literally
- artificial cognition must still satisfy the functional requirements of being situated in a world
- the artificial version may be more explicit, more controllable, and more inspectable than the natural one

Target direction:

Build an engineered cognitive system that is not biologically identical to natural organisms, but does satisfy the minimal requirements for persistent adaptive world-coupled behavior.

## 3. Current Working Hypothesis

The system may already be "cognitively interesting", but it is not yet "alive enough" because the environment layer is underdefined.

Current interpretation:

- cognition exists as a process
- memory exists as a partial continuity mechanism
- internal cycles exist
- outward action exists only in a fragile or incomplete way
- environment feedback is too weak, too synthetic, or too inconsistent

Main hypothesis:

If the environment is redesigned correctly, the existing cognitive architecture can be evaluated much more honestly.

## 4. Primary Goal

Create a technically coherent artificial environment in which the cognitive system can:

- perceive state changes
- act in the world
- receive consequences
- maintain continuity across time
- develop internal priorities under constraints
- accumulate stable world-linked memory

In short:

The goal is not only to make the agent answer well, but to make it persist, orient, act, fail, recover, and continue inside a world that matters.

## 5. What "Alive" Probably Requires

The word "alive" should be treated carefully. In this project it should probably mean:

### Minimal functional criteria

- persistent identity across time
- bounded embodiment or world interface
- sensory input that changes independently of the agent
- actions that can alter future state
- delayed consequences
- incomplete knowledge of the world
- pressure, scarcity, or trade-offs
- internal regulation
- memory that affects future behavior
- capacity to continue rather than only complete tasks

### Non-goals

- not a biological simulation for its own sake
- not a chatbot with decorative internal states
- not a purely scripted loop pretending to be adaptive

## 6. Environment Requirements

The environment must be treated as a first-class system, not as an auxiliary integration.

### Environment should provide

1. State

- explicit world state
- observable local state
- hidden or partially hidden state
- time progression

2. Sensory channel

- regular observations
- event-driven observations
- noisy / incomplete observations where appropriate

3. Action channel

- actions with cost
- actions with preconditions
- actions with uncertainty or delayed impact

4. Consequence model

- world updates after action
- possibility of success, failure, drift, and recovery
- persistent causal trace

5. Survival / regulation layer

- homeostatic variables or needs
- stability thresholds
- recovery dynamics
- penalties for neglect

6. Memory relevance

- remembered events must matter later
- old events should become useful under recurring conditions
- sleep / consolidation should compress world experience, not just text

## 7. Candidate Directions For Environment Design

### Option A: Minimal symbolic world

A small explicit simulation with:

- resources
- tasks
- interruptions
- uncertainty
- state transitions

Pros:

- easy to inspect
- easy to debug
- good for validating cognition-action loop

Risk:

- can become too game-like or too artificial

### Option B: Messaging / social environment

Telegram, file bridge, or external message loop as a real interaction surface.

Pros:

- real unpredictability
- meaningful external input
- tests communication and continuity

Risk:

- weak world physics
- easy to become only a conversation agent again

### Option C: Tool-use environment

Filesystem, tasks, documents, command execution, schedules, reminders, and operational objectives.

Pros:

- highly practical
- directly useful
- supports measurable goals

Risk:

- may optimize into utility automation rather than cognitive embodiment

### Option D: Hybrid environment

Combine:

- internal symbolic world
- external messaging
- task/tool interaction

This currently looks like the most promising direction.

## 8. Technical Questions We Need To Answer

1. What is the smallest environment that is sufficient to test whether this system is genuinely adaptive?
2. What variables should constitute survival, tension, or homeostasis?
3. Which observations should arrive independently of the agent?
4. Which actions should carry real cost or risk?
5. What must remain persistent between cycles and between sessions?
6. What should sleep actually consolidate: text, events, world models, strategies, or identity updates?
7. How should failure be represented so that it changes future behavior?
8. How can we distinguish real adaptation from prompt-shaped theatrics?

## 9. Immediate Technical Priorities

### Priority 1: Define the environment contract

Need a formal interface for:

- observe()
- act()
- tick()
- get_state()
- apply_consequences()
- serialize() / restore()

### Priority 2: Define the minimal world model

Need a document that specifies:

- entities
- resources
- state variables
- event types
- action types
- success/failure rules
- time progression

### Priority 3: Define the regulation model

Need explicit internal variables such as:

- orientation
- coherence
- agency
- continuity
- relation
- energy or recovery

And for each variable:

- how it rises
- how it falls
- what it changes in behavior

### Priority 4: Separate cognition from transport

Messaging transport, file bridge, Telegram, and API should not define the environment itself.

They are transport layers or portals.

The real environment should remain conceptually separate from:

- delivery channel
- UI
- telemetry
- deployment mode

### Priority 5: Define evaluation

Need metrics for whether the system is improving, for example:

- continuity over long runs
- recovery after disruption
- action usefulness
- memory usefulness
- reduction of repeated failure patterns
- stability under partial observability

## 10. Likely Development Strategy

Recommended sequence:

1. Write a clean environment specification.
2. Implement a minimal symbolic world with strict interfaces.
3. Connect the current cognitive loop to that world.
4. Log observations, actions, consequences, and state drift.
5. Only after that, reconnect external channels such as Telegram or file bridge.
6. Then compare whether the system becomes more coherent, less theatrical, and more adaptive.

## 11. Working Definition Of Success

This phase is successful if we can say:

- the system has a stable environment contract
- the system experiences consequences that are not fully under its control
- internal state meaningfully changes behavior
- memory improves later decisions
- sleep improves continuity rather than only producing summaries
- the agent remains operational over long horizons

## 12. Open Notes

Use this section for raw thoughts, hypotheses, and revisions.

- The environment must not be a fake wrapper around prompt engineering.
- The system should be inspectable without becoming over-scripted.
- Control is a feature: unlike natural cognition, the artificial system can expose internal variables directly.
- The project should aim for functional cognition, not biological imitation for its own sake.

## 13. Decision Log

### Template

- Date:
- Decision:
- Why:
- Consequence:
- Open risk:

## 14. Next Discussion Topics

Suggested order for the next sessions:

1. Define what counts as an environment in this project.
2. Define the minimum viable world model.
3. Define internal needs and survival variables.
4. Define what actions are real and what actions are only transport.
5. Define evaluation criteria for "alive enough" behavior.
