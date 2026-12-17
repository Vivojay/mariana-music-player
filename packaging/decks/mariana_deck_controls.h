#pragma once

#include <QJsonArray>
#include <QJsonObject>
#include <QString>

#include <algorithm>
#include <cmath>
#include <limits>

#include "control/controlobject.h"
#include "mixer/basetrackplayer.h"
#include "mixer/playermanager.h"
#include "track/track.h"

namespace mariana {
namespace {

struct DeckValue {
    const char* name;
    const char* control;
    double minimum;
    double maximum;
};

constexpr DeckValue kDeckValues[] = {
        {"volume", "volume", 0.0, 1.0},
        {"gain", "pregain", 0.0, 4.0},
        {"rate", "rate_ratio", 0.5, 2.0},
        {"pitch", "pitch_adjust", -3.0, 3.0},
        {"mute", "mute", 0.0, 1.0},
        {"pfl", "pfl", 0.0, 1.0},
        {"keylock", "keylock", 0.0, 1.0},
        {"quantize", "quantize", 0.0, 1.0},
        {"slip", "slip_enabled", 0.0, 1.0},
};

ControlObject* control(const QString& group, const QString& key) {
    return ControlObject::getControl(ConfigKey(group, key));
}

QJsonValue controlValue(const QString& group, const QString& key) {
    const auto* item = control(group, key);
    if (!item || !std::isfinite(item->get())) {
        return QJsonValue(QJsonValue::Null);
    }
    return item->get();
}

QString effectGroup(int unit) {
    return QStringLiteral("[EffectRack1_EffectUnit%1]").arg(unit);
}

QString eqGroup(const QString& group) {
    return QStringLiteral("[EqualizerRack1_%1_Effect1]").arg(group);
}

QJsonObject deckSnapshot(PlayerManager* players, int deck) {
    const auto group = PlayerManager::groupForDeck(deck - 1);
    const auto* player = players->getPlayer(group);
    const auto track = player ? player->getLoadedTrack() : TrackPointer{};
    QJsonObject data{{QStringLiteral("deck"), deck},
            {QStringLiteral("path"), track ? track->getLocation() : QString{}},
            {QStringLiteral("title"), track ? track->getTitle() : QString{}},
            {QStringLiteral("playing"), controlValue(group, QStringLiteral("play")).toDouble() > 0}};
    for (const auto* key : {"duration", "playposition", "bpm", "file_bpm", "visual_key",
                 "sync_mode", "loop_enabled", "beatloop_size", "loop_start_position",
                 "loop_end_position", "track_loaded"}) {
        data.insert(QLatin1String(key), controlValue(group, QLatin1String(key)));
    }
    for (const auto& value : kDeckValues) {
        data.insert(QLatin1String(value.name), controlValue(group, QLatin1String(value.control)));
    }
    QJsonArray eq;
    for (int band = 1; band <= 3; ++band) {
        eq.append(controlValue(eqGroup(group), QStringLiteral("parameter%1").arg(band)));
    }
    data.insert(QStringLiteral("eq"), eq);
    QJsonArray cues;
    for (int slot = 1; slot <= 8; ++slot) {
        const auto prefix = QStringLiteral("hotcue_%1_").arg(slot);
        cues.append(QJsonObject{{QStringLiteral("slot"), slot},
                {QStringLiteral("status"), controlValue(group, prefix + QStringLiteral("status"))},
                {QStringLiteral("position"), controlValue(group, prefix + QStringLiteral("position"))}});
    }
    data.insert(QStringLiteral("hotcues"), cues);
    return data;
}

QJsonObject stateSnapshot(PlayerManager* players) {
    QJsonArray decks;
    for (int deck = 1; deck <= std::min(4, players->numberOfDecks()); ++deck) {
        decks.append(deckSnapshot(players, deck));
    }
    QJsonArray effects;
    for (int unit = 1; unit <= 4; ++unit) {
        QJsonArray channels;
        for (int deck = 1; deck <= std::min(4, players->numberOfDecks()); ++deck) {
            channels.append(controlValue(effectGroup(unit),
                    QStringLiteral("group_%1_enable").arg(PlayerManager::groupForDeck(deck - 1))));
        }
        effects.append(QJsonObject{{QStringLiteral("unit"), unit},
                {QStringLiteral("mix"), controlValue(effectGroup(unit), QStringLiteral("mix"))},
                {QStringLiteral("decks"), channels}});
    }
    return {{QStringLiteral("decks"), decks},
            {QStringLiteral("effects"), effects},
            {QStringLiteral("crossfader"), controlValue(QStringLiteral("[Master]"), QStringLiteral("crossfader"))},
            {QStringLiteral("main_gain"), controlValue(QStringLiteral("[Master]"), QStringLiteral("gain"))},
            {QStringLiteral("headphone_gain"), controlValue(QStringLiteral("[Master]"), QStringLiteral("headGain"))},
            {QStringLiteral("headphone_mix"), controlValue(QStringLiteral("[Master]"), QStringLiteral("headMix"))},
            {QStringLiteral("main_meter"), controlValue(QStringLiteral("[Main]"), QStringLiteral("vu_meter"))},
            {QStringLiteral("main_clipping"), controlValue(QStringLiteral("[Main]"), QStringLiteral("peak_indicator"))},
            {QStringLiteral("recording"), controlValue(QStringLiteral("[Recording]"), QStringLiteral("status"))}};
}

QJsonObject bridgeError(const char* message) {
    return {{QStringLiteral("error"), QLatin1String(message)}};
}

QJsonObject setControl(const QString& group, const QString& key, double value) {
    auto* item = control(group, key);
    if (!item) {
        return bridgeError("That control is unavailable in this Mixxx session.");
    }
    item->set(value);
    const double current = item->get();
    return {{QStringLiteral("observed"), current},
            {QStringLiteral("confirmed"), std::abs(value - current) <= 0.0001}};
}

QJsonObject pulseControl(const QString& group, const QString& key) {
    auto* item = control(group, key);
    if (!item) {
        return bridgeError("That control is unavailable in this Mixxx session.");
    }
    item->set(1.0);
    item->set(0.0);
    return {{QStringLiteral("submitted"), true}};
}

bool inRange(double value, double minimum, double maximum) {
    return std::isfinite(value) && value >= minimum && value <= maximum;
}

QJsonObject applyOperation(PlayerManager* players, const QJsonObject& request) {
    const QString op = request.value(QStringLiteral("action")).toString();
    const double value = request.value(QStringLiteral("value")).toDouble(std::numeric_limits<double>::quiet_NaN());
    const int deck = request.value(QStringLiteral("deck")).toInt();
    const int slot = request.value(QStringLiteral("slot")).toInt();

    if (op == QStringLiteral("record-start") || op == QStringLiteral("record-stop")) {
        const QString recording = QStringLiteral("[Recording]");
        const auto current = controlValue(recording, QStringLiteral("status"));
        if (!current.isDouble()) {
            return bridgeError("Mixxx recording is unavailable.");
        }
        if ((current.toInt() != 0) == (op == QStringLiteral("record-start"))) {
            return {{QStringLiteral("recording"), current}};
        }
        auto result = pulseControl(recording, QStringLiteral("toggle_recording"));
        result.insert(QStringLiteral("recording"), controlValue(recording, QStringLiteral("status")));
        return result;
    }

    const QString master = QStringLiteral("[Master]");
    if (op == QStringLiteral("crossfader") || op == QStringLiteral("headphone-mix")) {
        if (!inRange(value, -1.0, 1.0)) {
            return bridgeError("Expected a mixer position between -1 and 1.");
        }
        return setControl(master, op == QStringLiteral("crossfader")
                        ? QStringLiteral("crossfader") : QStringLiteral("headMix"), value);
    }
    if (op == QStringLiteral("main-gain") || op == QStringLiteral("headphone-gain")) {
        if (!inRange(value, 0.0, 5.0)) {
            return bridgeError("Expected a gain multiplier between 0 and 5.");
        }
        return setControl(master, op == QStringLiteral("main-gain")
                        ? QStringLiteral("gain") : QStringLiteral("headGain"), value);
    }
    if (op == QStringLiteral("fx-mix")) {
        if (slot < 1 || slot > 4 || !inRange(value, 0.0, 1.0)) {
            return bridgeError("Choose FX unit 1–4 and a dry/wet ratio from 0 to 1.");
        }
        return setControl(effectGroup(slot), QStringLiteral("mix"), value);
    }
    if (deck < 1 || deck > 4 || deck > players->numberOfDecks()) {
        return bridgeError("Choose a Mixxx deck that is available.");
    }
    const QString group = PlayerManager::groupForDeck(deck - 1);
    auto* player = players->getPlayer(group);
    if (!player) {
        return bridgeError("The target Mixxx deck does not exist.");
    }
    if (op == QStringLiteral("fx-route")) {
        if (slot < 1 || slot > 4 || (value != 0.0 && value != 1.0)) {
            return bridgeError("Choose FX unit 1–4 and on or off.");
        }
        return setControl(effectGroup(slot), QStringLiteral("group_%1_enable").arg(group), value);
    }
    for (const auto& entry : kDeckValues) {
        if (op == QLatin1String(entry.name)) {
            if (!inRange(value, entry.minimum, entry.maximum)) {
                return bridgeError("The control value is outside its allowed range.");
            }
            return setControl(group, QLatin1String(entry.control), value);
        }
    }
    if (op == QStringLiteral("pause")) {
        return setControl(group, QStringLiteral("play"), 0.0);
    }
    if (!player->getLoadedTrack()
            || controlValue(group, QStringLiteral("track_loaded")).toDouble() <= 0.0) {
        return bridgeError("Wait for a track to finish loading on the target deck.");
    }
    if (op == QStringLiteral("play")) {
        return setControl(group, QStringLiteral("play"), 1.0);
    }
    if (op == QStringLiteral("seek")) {
        const double duration = controlValue(group, QStringLiteral("duration")).toDouble();
        if (duration <= 0.0 || !inRange(value, 0.0, duration)) {
            return bridgeError("The seek target is outside the loaded track.");
        }
        return setControl(group, QStringLiteral("playposition"), value / duration);
    }
    if (op == QStringLiteral("cue")) {
        return pulseControl(group, QStringLiteral("cue_goto"));
    }
    if (op == QStringLiteral("cue-button")) {
        return pulseControl(group, QStringLiteral("cue_default"));
    }
    if (op == QStringLiteral("sync")) {
        return pulseControl(group, QStringLiteral("beatsync"));
    }
    if (op == QStringLiteral("eject")) {
        if (controlValue(group, QStringLiteral("play")).toDouble() > 0.0) {
            return bridgeError("Pause the target deck before ejecting its track.");
        }
        return pulseControl(group, QStringLiteral("eject"));
    }
    if (op == QStringLiteral("loop")) {
        if (value == 0.0) {
            return setControl(group, QStringLiteral("loop_enabled"), 0.0);
        }
        if (!inRange(value, 0.03125, 512.0)) {
            return bridgeError("A loop length must be between 1/32 and 512 beats.");
        }
        if (controlValue(group, QStringLiteral("file_bpm")).toDouble() <= 0.0) {
            return bridgeError("Mixxx needs an analysed tempo before it can set a beat loop.");
        }
        const auto size = setControl(group, QStringLiteral("beatloop_size"), value);
        return size.contains(QStringLiteral("error")) ? size
                : pulseControl(group, QStringLiteral("beatloop_activate"));
    }
    if (op == QStringLiteral("eq")) {
        if (slot < 1 || slot > 3 || !inRange(value, 0.0, 4.0)) {
            return bridgeError("Expected EQ band 1–3 and a multiplier between 0 and 4.");
        }
        return setControl(eqGroup(group), QStringLiteral("parameter%1").arg(slot), value);
    }

    const auto prefix = QStringLiteral("hotcue_%1_").arg(slot);
    if (slot >= 1 && slot <= 8) {
        if (op == QStringLiteral("hotcue-set")) {
            return pulseControl(group, prefix + QStringLiteral("set"));
        }
        if (op == QStringLiteral("hotcue-goto")) {
            return pulseControl(group, prefix + QStringLiteral("goto"));
        }
        if (op == QStringLiteral("hotcue-clear")) {
            return pulseControl(group, prefix + QStringLiteral("clear"));
        }
    }
    return bridgeError("Unknown Mixxx bridge operation.");
}

} // namespace
} // namespace mariana
