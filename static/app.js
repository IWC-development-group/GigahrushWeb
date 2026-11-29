'use strict';

(function () {
  const byId = (id) => document.getElementById(id);
  const els = {
    status: byId('status'),
    connectForm: byId('connect-form'),
    connectButton: byId('connect-button'),
    nick: byId('nick'),
    map: byId('map'),
    mapMeta: byId('map-meta'),
    log: byId('log'),
    serverLog: byId('server-log'),
    commandForm: byId('command-form'),
    command: byId('command'),
    chatForm: byId('chat-form'),
    chat: byId('chat')
  };

  const MAX_LINES = 200;
  let source = null;
  let connected = false;
  let nick = '';

  const str = (value) => (value === null || value === undefined ? '' : String(value));
  const list = (value) => (Array.isArray(value) ? value : []);
  const obj = (value) => (value && typeof value === 'object' ? value : {});
  const label = (item) => {
    if (item && typeof item === 'object') {
      return str(item.description || item.name || JSON.stringify(item));
    }
    return str(item);
  };
  const numbered = (items) => list(items).map((item, index) => `${index + 1}. ${label(item)}`).join('\n');
  const joinLines = (lines) => lines.join('\n');

  function setStatus(text, kind) {
    els.status.textContent = text;
    els.status.className = 'status' + (kind ? ' status--' + kind : '');
  }

  function append(container, value, kind) {
    const entry = typeof value === 'string' ? { text: value, kind } : value;
    if (!entry || !entry.text) return;

    const node = document.createElement('div');
    node.className = 'line' + (entry.kind ? ' line--' + entry.kind : '');
    node.textContent = entry.text;
    container.appendChild(node);

    while (container.children.length > MAX_LINES) {
      container.removeChild(container.firstElementChild);
    }
    container.scrollTop = container.scrollHeight;
  }

  async function postJson(url, payload) {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.ok === false) {
      throw new Error(str(data.error) || `HTTP ${response.status}`);
    }
    return data;
  }

  function formatLook(content) {
    const coords = obj(content.coordinates);
    const lines = [
      `${str(content.locationName)} : Этаж ${str(coords.floor)}`,
      `Координаты: [${str(coords.x)}, ${str(coords.y)}]`,
      '',
      '=== ОПИСАНИЕ ===',
      str(content.locationDescription)
    ];

    if (list(content.items).length) {
      lines.push('', '=== ПРЕДМЕТЫ ===', numbered(content.items));
    }
    if (list(content.enemies).length) {
      lines.push('', '=== ВРАГИ ===', numbered(content.enemies));
    }
    if (list(content.sides).length) {
      lines.push('', `Вы можете пойти на ${list(content.sides).join(' ')}`);
    }
    if (coords.canGoUp === true) lines.push('', 'Из этой локации можно подняться на этаж выше');
    if (coords.canGoDown === true) lines.push('', 'Из этой локации можно опуститься на этаж ниже');
    if (coords.isExitBroken === true) lines.push('', 'Выход сломан: почините его, чтобы менять этаж');

    return { text: joinLines(lines), kind: 'item' };
  }

  function formatMe(content) {
    const fields = [
      ['Имя', str(content.username)],
      ['Уровень', str(content.level)],
      ['Опыт', str(content.exp)],
      ['До следующего уровня', str(content.expToLU)],
      ['Вместимость инвентаря', str(content.maxInventory)],
      ['Здоровье', str(content.health)],
      ['Броня', str(content.armor)],
      ['Навык владения оружием', str(content.weaponSkill)]
    ];
    if (content.currentWeapon) fields.push(['Текущее оружие', str(content.currentWeapon)]);
    return { text: fields.map(([name, value]) => `${name}: ${value}`).join('\n'), kind: 'item' };
  }

  function formatInventorySection(title, items, kind) {
    const values = list(items);
    if (!values.length) return '';
    return joinLines(['', `=== ${title} ===`, numbered(values)]);
  }

  function formatHelp(content) {
    const rows = list(content.help).map((item) => `${str(item.name)} - ${str(item.description)}`);
    return { text: rows.join('\n') || 'Список команд пуст', kind: 'info' };
  }

  function formatEnemyStep(step) {
    const data = obj(step);
    if (!Object.keys(data).length) return '';
    const lines = [`${str(data.enemyName)} сказал: ${str(data.replic)}`];
    if (data.hasArmor === true) {
      lines.push(`${str(data.enemyName)} ударил вас на ${str(data.loseHealth)} урона и снёс ${str(data.loseArmor)} единиц брони.`);
    } else {
      lines.push(`${str(data.enemyName)} ударил вас на ${str(data.loseHealth)} урона.`);
    }
    lines.push(`Ваше здоровье: ${str(data.currentHealth)}`, `Ваша броня: ${str(data.currentArmor)}`);
    return joinLines(lines);
  }

  function formatDeath(data) {
    const death = obj(data);
    if (death.isDead !== true) return '';
    const lines = [
      `Вы умерли, вещи остались в комнате [${str(death.x)}, ${str(death.y)}] на ${str(death.Floor)} этаже`
    ];
    if (death.canRespawn === false) {
      lines.push('Вы не можете возродиться во время самосбора');
    }
    return joinLines(lines);
  }

  function formatLevelUp(data) {
    const level = obj(data);
    if (level.isLevelUp !== true) return '';
    return joinLines([
      `Вы получили новый уровень: ${str(level.newLevel)}`,
      `Опыта до следующего уровня: ${str(level.nextLevelExp)}`
    ]);
  }

  function withExtras(text, content, kind) {
    const parts = [text];
    const enemy = formatEnemyStep(content.enemyStep);
    if (enemy) parts.push(enemy);
    const death = formatDeath(content.checkPlayerDeath);
    if (death) parts.push(death);
    const level = formatLevelUp(content.levelUp);
    if (level) parts.push(level);
    return { text: joinLines(parts), kind: kind || 'info' };
  }

  function formatAnswer(content) {
    if (typeof content === 'string') return { text: content, kind: 'info' };
    const data = obj(content);
    const type = str(data.type);
    const error = (text) => ({ text, kind: 'error' });

    switch (type) {
      case 'Look':
        return formatLook(data);
      case 'Move':
        if (data.canMove === false) return error('Вы не можете пойти в эту сторону!');
        if (data.unknownSide === true) return error('Неизвестная сторона!');
        if (data.moved === true && data.look) {
          const nested = obj(data.look);
          return formatAnswer(nested.content !== undefined ? nested.content : nested);
        }
        return { text: 'Вы переместились!', kind: 'item' };
      case 'Pickup':
        if (data.canPickup === false) return error('Нельзя подбирать предметы, пока в комнате есть враги');
        if (data.isInventoryFull === true) return error('Инвентарь полон');
        if (data.pickuped === true) return { text: `Вы подобрали ${str(data.item)}`, kind: 'item' };
        return error('Этого предмета нет в комнате');
      case 'Drop':
        return data.itemFound === false
          ? error('У вас нет этого предмета')
          : { text: `Вы выбросили ${str(data.dropped)}`, kind: 'item' };
      case 'Me':
        return formatMe(data);
      case 'Inventory': {
        const items = list(data.items);
        return { text: joinLines(['Инвентарь:', numbered(items)]), kind: 'item' };
      }
      case 'LookItem': {
        if (data.found !== true) return error('У вас нет этого предмета или врага в комнате');
        const target = obj(data.object);
        const fields = [
          target.type === 'Enemy' ? 'Враг' : 'Предмет',
          str(target.name),
          `Описание: ${str(target.description)}`
        ];
        if (target.type === 'Item') {
          if (target.ItemType === 'Weapon') fields.push(`Урон: ${str(target.damage)}`);
          else if (target.ItemType === 'Armor') fields.push(`Броня: ${str(target.armor)}`);
          else if (target.ItemType === 'Heal') fields.push(`Здоровье: ${str(target.heal)}`);
          else fields.push('Нельзя использовать');
        } else if (target.type === 'Enemy') {
          fields.push(`Здоровье: ${str(target.health)}`, `Урон: ${str(target.damage)}`);
        }
        return { text: joinLines(fields), kind: 'item' };
      }
      case 'UseItem': {
        if (data.haveItem !== true) return error('У вас нет этого предмета');
        const item = obj(data.item);
        if (item.type === 'Component') return error('Вы не можете использовать компонент');
        if (item.type === 'Weapon') return error('Оружие можно только экипировать');
        if (item.used === true) {
          const gain = item.type === 'Heal' ? `здоровья: ${str(item.heal)}` : `брони: ${str(item.armor)}`;
          return withExtras(`Вы использовали ${str(item.name)}\n${str(item.description)}\nВам добавлено ${gain}`, data, 'item');
        }
        return withExtras('У вас уже полное здоровье/броня', data, 'item');
      }
      case 'Craft':
        if (data.noItemFound === true) return error('Такой предмет не найден');
        if (data.noResources === true) return error('Недостаточно ресурсов для крафта');
        if (data.noCraftFound === true) return error('У этого предмета нет крафтов');
        return {
          text: joinLines([
            `Вы скрафтили ${str(data.craftedItem)}`,
            formatInventorySection('Потерянные предметы', data.lostedItems)
          ]),
          kind: 'item'
        };
      case 'ChangeFloor':
        if (data.isPlayerBrokeElevator === true) return error('Вы сломали выход: почините его, чтобы менять этаж');
        if (data.isElevatorBroken === true) return error('Выход сломан');
        if (data.canChange === false) return error('Нельзя поменять этаж в этой комнате');
        if (data.canGoUp === false) return error('Нельзя подняться выше');
        if (data.canGoDown === false) return error('Нельзя опуститься ниже');
        if (data.changed === true) {
          return {
            text: `${data.moveType === 1 ? 'Вы поднялись на' : 'Вы опустились на'} ${str(data.changedFloor)} этаж`,
            kind: 'item'
          };
        }
        return { text: 'Этаж не изменён', kind: 'info' };
      case 'Recipes':
        return { text: joinLines(['Доступные крафты:', numbered(data.enableCrafts)]), kind: 'item' };
      case 'Equip':
        if (data.canEquip === false) return error('Вы не можете экипировать этот предмет');
        if (data.equiped === false) return error('Предмет не найден');
        return { text: `Вы экипировали ${str(data.wep)}`, kind: 'item' };
      case 'RepairExit':
        if (data.canFixThisRoom === false) return error('В этой комнате нечего чинить');
        if (data.haveResources === false) {
          const need = list(data.needRes).map((item, index) => `${index + 1}. ${str(item.name)} (${str(item.count)} шт.)`);
          return { text: joinLines(['Недостаточно ресурсов для починки', 'Необходимо:', ...need]), kind: 'error' };
        }
        if (data.isExitBroken === false) return error('Выход не сломан');
        return {
          text: joinLines(['Вы починили выход!', 'Вы потеряли:', numbered(data.lostedItems)]),
          kind: 'item'
        };
      case 'PlayersInRoom':
        return { text: joinLines(['Игроки в этой комнате:', numbered(data.players)]), kind: 'item' };
      case 'Battle': {
        if (data.enemyInBattle === true) {
          return { text: `${str(data.enemyInBattlePlayerName)} уже дерётся с этим врагом!`, kind: 'error' };
        }
        if (data.startedBattle === false) return error('Этого врага нет в комнате');
        return withExtras(`Вы вступили в битву с ${str(data.startedBattleWith)}`, data, 'error');
      }
      case 'Attack': {
        if (data.inBattle === false) return error('Вы не в битве!');
        if (data.wepEquiped === false) return error('У вас не экипировано оружие!');
        const lines = [
          `Вы нанесли ${str(data.enemyName)} ${str(data.makeDamage)} + ${str(data.skillDamage)} урона (осталось ${str(data.enemyRemainHealth)} здоровья)`
        ];
        if (data.isEnemyDead === true) {
          lines.push(`Вы победили и получили ${str(data.winExp)} опыта`);
          lines.push(data.pickedUpWinItem === true
            ? `Вы получили предмет ${str(data.itemFromEnemy)}`
            : 'Инвентарь полон — предмет не подобран');
        }
        return withExtras(joinLines(lines), data, 'item');
      }
      case 'Skip':
        if (data.inBattle === false) return { text: 'Вы не в битве', kind: 'info' };
        return withExtras('Вы пропустили ход', data, 'info');
      case 'unknown':
        return error('Неизвестная команда!');
      case 'inBattle':
        return error('Нельзя использовать эту команду в бою!');
      case 'badSyntax':
        return error('Неправильный синтаксис!');
      case 'Help':
        return formatHelp(data);
      case 'SessionError':
        return error(str(data.text));
      case 'SamosborDeath':
        return { text: formatDeath(data.death) || 'Самосбор', kind: 'error' };
      case 'Respawn':
        return { text: 'Вы возродились!', kind: 'item' };
      case 'youDead':
        return error('Вы не можете использовать команды, пока мертвы!');
      case 'RecipesItem':
        if (data.foundItem === false) return error('Предмет не найден');
        return { text: joinLines(['Крафты с этим предметом:', numbered(data.itemsToCraft)]), kind: 'item' };
      case 'Recipe':
        if (data.foundItem === false) return error('Предмет не найден');
        if (data.foundRecipe === false) return error('Этот предмет не крафтится');
        return { text: joinLines(['Рецепт предмета:', numbered(data.recipe)]), kind: 'item' };
      case 'Message':
        return { text: `${str(data.from)} сказал: ${str(data.msg)}`, kind: 'chat' };
      default:
        return { text: JSON.stringify(data, null, 2), kind: 'system' };
    }
  }

  function formatServer(content) {
    if (typeof content === 'string') return { text: content, kind: 'server' };
    const data = obj(content);
    switch (str(data.type)) {
      case 'NewPlayer':
        return { text: `* Игрок ${str(data.name)} подключился!`, kind: 'server' };
      case 'PlayerDisconnect':
        return { text: `* Игрок ${str(data.name)} отключился!`, kind: 'server' };
      case 'SamosborWait':
        return {
          text: `* Через ${str(data.time)} секунд начнётся самосбор! Укрытия: ${list(data.savePlaces).join(' ')}`,
          kind: 'server'
        };
      case 'SamosborStarted':
        return { text: '* Начался самосбор! Переждите его в укрытии!', kind: 'server' };
      case 'SamosborEnded':
        return { text: '* Самосбор завершился, можно выходить из укрытий!', kind: 'server' };
      default:
        return { text: JSON.stringify(data, null, 2), kind: 'server' };
    }
  }

  function handleEvent(packet) {
    const data = obj(packet);
    if (data.type === 'ASNWER' || data.type === 'MessageSend') return;

    if (data.type === 'MAP') {
      els.map.textContent = typeof data.content === 'string' ? data.content : JSON.stringify(data.content, null, 2);
      els.mapMeta.textContent = 'обновлено ' + new Date().toLocaleTimeString('ru-RU', { hour12: false });
      return;
    }
    if (data.type === 'SERVER') {
      append(els.serverLog, formatServer(data.content));
      return;
    }
    if (data.type === 'ANSWER') {
      append(els.log, formatAnswer(data.content));
      return;
    }
    append(els.log, { text: 'Неизвестный пакет: ' + JSON.stringify(data), kind: 'system' });
  }

  function openEvents() {
    if (source || typeof EventSource === 'undefined') {
      if (typeof EventSource === 'undefined') append(els.log, { text: 'EventSource не поддерживается браузером', kind: 'error' });
      return;
    }
    source = new EventSource('/api/events');
    source.onopen = () => {
      if (connected) setStatus(`Подключено: ${nick}`, 'online');
    };
    source.onmessage = (event) => {
      try {
        handleEvent(JSON.parse(event.data));
      } catch (error) {
        append(els.log, { text: `Ошибка разбора события: ${str(error.message)}`, kind: 'error' });
      }
    };
    source.onerror = () => {
      if (!connected) return;
      setStatus('Переподключение к потоку…');
      const old = source;
      source = null;
      old.close();
      setTimeout(() => {
        if (connected) openEvents();
      }, 1000);
    };
  }

  async function sendCommand(command) {
    const value = str(command).trim();
    if (!value) return;
    append(els.log, { text: '> ' + value, kind: 'system' });
    try {
      await postJson('/api/command', { command: value });
    } catch (error) {
      append(els.log, { text: `Ошибка отправки: ${str(error.message)}`, kind: 'error' });
    }
  }

  els.connectForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const value = els.nick.value.trim();
    if (!value) {
      append(els.log, { text: 'Введите ник', kind: 'error' });
      return;
    }

    els.connectButton.disabled = true;
    setStatus('Подключение…');
    try {
      await postJson('/api/connect', { nick: value });
      connected = true;
      nick = value;
      setStatus(`Подключено: ${nick}`, 'online');
      append(els.log, { text: `> подключение как ${nick}`, kind: 'system' });
      if (source) {
        source.close();
        source = null;
      }
      openEvents();
    } catch (error) {
      connected = false;
      setStatus('Ошибка подключения', 'error');
      append(els.log, { text: `Ошибка подключения: ${str(error.message)}`, kind: 'error' });
    } finally {
      els.connectButton.disabled = false;
    }
  });

  els.commandForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const value = els.command.value;
    els.command.value = '';
    sendCommand(value);
  });

  els.chatForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const message = els.chat.value.trim();
    if (!message) return;
    els.chat.value = '';
    sendCommand(/^say\s+/i.test(message) ? message : `say ${message}`);
  });

  document.querySelectorAll('[data-command]').forEach((button) => {
    button.addEventListener('click', () => sendCommand(button.getAttribute('data-command')));
  });

}());
