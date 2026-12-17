#pragma once

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QHostAddress>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLockFile>
#include <QPointer>
#include <QSaveFile>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTimer>
#include <QUuid>

#include <memory>

#include "control/controlobject.h"
#include "library/library.h"
#include "library/trackcollectionmanager.h"
#include "mariana_deck_controls.h"
#include "mixer/basetrackplayer.h"
#include "mixer/playermanager.h"
#include "track/track.h"

namespace mariana {
namespace {

constexpr int kMaxRequestBytes = 65536;
constexpr int kLoadTimeoutMs = 10000;
constexpr auto kBusyProperty = "_marianaLiveLoadBusy";

void sendReply(QTcpSocket* socket, const QJsonObject& reply) {
    if (!socket || socket->state() != QAbstractSocket::ConnectedState) {
        return;
    }
    socket->write(QJsonDocument(reply).toJson(QJsonDocument::Compact) + '\n');
    socket->disconnectFromHost();
}

void sendError(QTcpSocket* socket, const QString& error) {
    sendReply(socket, {{QStringLiteral("error"), error}});
}

void loadTrack(QTcpSocket* socket,
        QTcpServer* server,
        PlayerManager* players,
        Library* library,
        const QJsonObject& request) {
    const int deck = request.value(QStringLiteral("deck")).toInt();
    if (deck < 1 || deck > 4 || deck > players->numberOfDecks()) {
        sendError(socket, QStringLiteral("Choose a Mixxx deck that exists."));
        return;
    }
    const QFileInfo file(request.value(QStringLiteral("path")).toString());
    const QString path = file.canonicalFilePath();
    if (!file.isAbsolute() || !file.isFile() || !file.isReadable() || path.isEmpty()) {
        sendError(socket, QStringLiteral("Mixxx could not read the requested audio file."));
        return;
    }

    const QString group = PlayerManager::groupForDeck(deck - 1);
    auto* player = players->getPlayer(group);
    if (!player || player->property(kBusyProperty).toBool()) {
        sendError(socket, QStringLiteral("The target Mixxx deck is unavailable or already loading."));
        return;
    }
    if (ControlObject::get(ConfigKey(group, QStringLiteral("play"))) > 0.0) {
        sendError(socket, QStringLiteral("The target Mixxx deck is playing. Pause it before loading."));
        return;
    }

    const auto track = library->trackCollectionManager()->getOrAddTrack(TrackRef::fromFilePath(path));
    if (!track) {
        sendError(socket, QStringLiteral("Mixxx could not open the requested track."));
        return;
    }

    auto* deadline = new QTimer(server);
    deadline->setSingleShot(true);
    player->setProperty(kBusyProperty, true);
    const QPointer<QTcpSocket> client(socket);
    const QPointer<BaseTrackPlayer> target(player);
    const auto finish = [client, target, deadline](const QJsonObject& reply) {
        if (!deadline->isActive()) {
            return;
        }
        deadline->stop();
        if (target) {
            target->setProperty(kBusyProperty, false);
        }
        sendReply(client.data(), reply);
        deadline->deleteLater();
    };
    QObject::connect(player, &BaseTrackPlayer::newTrackLoaded, deadline,
            [finish, deck, group, path](const TrackPointer& loaded) {
#ifdef Q_OS_WIN
                constexpr auto kPathCase = Qt::CaseInsensitive;
#else
                constexpr auto kPathCase = Qt::CaseSensitive;
#endif
                if (!loaded || QFileInfo(loaded->getLocation()).canonicalFilePath().compare(
                                       path, kPathCase) != 0) {
                    finish({{QStringLiteral("error"), QStringLiteral("Another track replaced the requested load.")}});
                    return;
                }
                if (ControlObject::get(ConfigKey(group, QStringLiteral("play"))) > 0.0) {
                    finish({{QStringLiteral("error"), QStringLiteral("The track loaded, but the deck is playing.")}});
                    return;
                }
                finish({{QStringLiteral("deck"), deck},
                        {QStringLiteral("path"), path},
                        {QStringLiteral("title"), loaded->getTitle()}});
            });
    QObject::connect(player, &BaseTrackPlayer::playerEmpty, deadline, [finish]() {
        finish({{QStringLiteral("error"), QStringLiteral("Mixxx could not load the track on the target deck.")}});
    });
    QObject::connect(deadline, &QTimer::timeout, deadline, [client, target, deadline]() {
        if (target) {
            target->setProperty(kBusyProperty, false);
        }
        sendError(client.data(), QStringLiteral("Mixxx did not confirm the load. Check the target deck."));
        deadline->deleteLater();
    });
    deadline->start(kLoadTimeoutMs);
    player->slotLoadTrack(track, false);
}

void startLiveLoader(QObject* parent, const QString& settingsPath, PlayerManager* players, Library* library) {
    const QDir settings(settingsPath);
    const QString enabled = settings.filePath(QStringLiteral("mariana-live-load.enabled"));
    if (!QFileInfo::exists(enabled) || !players || !library) {
        return;
    }
    auto lock = std::make_shared<QLockFile>(settings.filePath(QStringLiteral("mariana-live-load.lock")));
    if (!lock->tryLock(0)) {
        return;
    }

    auto* server = new QTcpServer(parent);
    server->setMaxPendingConnections(8);
    if (!server->listen(QHostAddress::LocalHost, 0)) {
        delete server;
        return;
    }
    const QString token = QUuid::createUuid().toString(QUuid::WithoutBraces);
    const QString address = settings.filePath(QStringLiteral("mariana-live-load.json"));
    QSaveFile file(address);
    if (!file.open(QIODevice::WriteOnly)) {
        delete server;
        return;
    }
#ifdef Q_OS_UNIX
    if (!file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner)) {
        delete server;
        return;
    }
#endif
    const auto info = QJsonDocument(QJsonObject{{QStringLiteral("version"), 1},
            {QStringLiteral("port"), static_cast<int>(server->serverPort())},
            {QStringLiteral("token"), token},
            {QStringLiteral("controls"), 1}}).toJson(QJsonDocument::Compact);
    if (file.write(info) != info.size() || !file.commit()) {
        delete server;
        return;
    }
    QObject::connect(QCoreApplication::instance(), &QCoreApplication::aboutToQuit, server,
            [address, server]() {
                server->close();
                QFile::remove(address);
            });
    QObject::connect(server, &QTcpServer::newConnection, server,
            [server, players, library, enabled, token, lock]() {
                Q_UNUSED(lock);
                while (auto* socket = server->nextPendingConnection()) {
                    socket->setReadBufferSize(kMaxRequestBytes);
                    QObject::connect(socket, &QTcpSocket::disconnected, socket, &QObject::deleteLater);
                    auto* inputTimeout = new QTimer(socket);
                    inputTimeout->setSingleShot(true);
                    QObject::connect(inputTimeout, &QTimer::timeout, socket, &QTcpSocket::disconnectFromHost);
                    const auto receive = [socket, server, players, library, inputTimeout, enabled, token]() {
                        if (!inputTimeout->isActive()) {
                            return;
                        }
                        if (socket->bytesAvailable() >= kMaxRequestBytes) {
                            inputTimeout->stop();
                            sendError(socket, QStringLiteral("Live load request is too large."));
                            return;
                        }
                        if (!socket->canReadLine()) {
                            return;
                        }
                        inputTimeout->stop();
                        const auto request = QJsonDocument::fromJson(socket->readLine(kMaxRequestBytes)).object();
                        if (!QFileInfo::exists(enabled) || request.value(QStringLiteral("token")).toString() != token) {
                            sendError(socket, QStringLiteral("Mixxx live loading is disabled or access was denied."));
                            return;
                        }
                        const QString operation = request.value(QStringLiteral("operation")).toString();
                        if (operation == QStringLiteral("state")) {
                            sendReply(socket, stateSnapshot(players));
                        } else if (operation == QStringLiteral("control")) {
                            auto result = applyOperation(players, request);
                            if (!result.contains(QStringLiteral("error"))) {
                                result.insert(QStringLiteral("state"), stateSnapshot(players));
                            }
                            sendReply(socket, result);
                        } else if (operation.isEmpty() || operation == QStringLiteral("load")) {
                            loadTrack(socket, server, players, library, request);
                        } else {
                            sendError(socket, QStringLiteral("Unsupported bridge request."));
                        }
                    };
                    QObject::connect(socket, &QTcpSocket::readyRead, socket, receive);
                    inputTimeout->start(3000);
                    receive();
                }
            });
}

} // namespace
} // namespace mariana
