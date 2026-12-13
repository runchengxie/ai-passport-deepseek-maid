#pragma once
// Host prototype only. No live session access, button registration or commands.
#include "local_terminal/power_policy.h"
#include "local_terminal/turn_controller.h"
#include <cstdint>

class DeskProbe {
public:
  enum class State : uint8_t { Running, Waiting, Done, Failed };
  struct Card {
    uint32_t revision = 0;
    State state = State::Running;
  };

private:
  Card slots_[4]{};
  uint8_t changed_ = 0;
  uint64_t held_ = 0;
  uint32_t epoch_ = 0;

public:
  TurnController turn;

  void Connect(uint32_t epoch) {
    if (epoch <= epoch_)
      return;
    epoch_ = epoch;
    changed_ = 0;
    for (auto &card : slots_)
      card = {};
  }
  void Receive(uint32_t epoch, unsigned slot, Card card) {
    if (!epoch || epoch != epoch_ || slot >= 4 ||
        card.revision <= slots_[slot].revision || card.state > State::Failed)
      return;
    slots_[slot] = card;
    if (card.state == State::Running)
      changed_ &= ~(1u << slot);
    else
      changed_ |= 1u << slot;
  }
  bool Take(unsigned slot, Card &out, bool visible) {
    if (!visible || !turn.CanStart() || slot >= 4 || !(changed_ & (1u << slot)))
      return false;
    changed_ &= ~(1u << slot);
    out = slots_[slot];
    return true;
  }
  uint64_t Press(bool open, bool menu, WakeMode wake) {
    if (menu || wake != WakeMode::Off || !turn.CanStart())
      return 0;
    return held_ = turn.Start(open);
  }
  void Release(uint64_t press) {
    if (!press || press != held_)
      return;
    held_ = 0;
    if (turn.phase() == TurnPhase::Connecting)
      turn.Cancel();
    else
      turn.Submit();
  }
};
