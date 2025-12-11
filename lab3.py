import json
import datetime as dt
from typing import List, Dict, Any, Type

class Person:
    def __init__(self, name: str, born_in: dt.datetime) -> None:
        self._name = name
        self._friends: List['Person'] = []
        self._born_in = born_in

    def add_friend(self, friend: 'Person') -> None:
        self._friends.append(friend)
        friend._friends.append(self)

    def __repr__(self):
        return f"<Person(name={self._name}, born={self._born_in.date()}, friends_count={len(self._friends)})>"


# ПОДХОД 1: ФУНКЦИОНАЛЬНЫЙ СТИЛЬ

"""
КОММЕНТАРИЙ К ФУНКЦИОНАЛЬНОМУ СТИЛЮ:

Особенности:
1 данные и поведение разделены. Функции encode/decode находятся снаружи класса
2 нарушение инкапсуляции: Функция вынуждена обращаться к защищенным атрибутам (начинающимся с _) напрямую (obj._name, obj._friends), 
так как у Person нет публичных геттеров для всего состояния
3 чистота: Функции стараются быть идемпотентными (хотя здесь они зависят от id() объектов)

Проблема
если внутренняя структура Person изменится (например, переименуют _name в _full_name), функции сериализации сломаются. Это "хрупкий" код из-за жесткой связности с приватными полями
"""

def functional_encode(obj: Person) -> str:
    #Сериализует граф объектов Person в JSON-строку
    #Решает проблему циклов путем создания плоского реестра объектов
    registry = {} # Словарь всех уникальных объектов {id: data}
    
    def traverse(current_obj: Person):
        obj_id = str(id(current_obj))
        if obj_id in registry:
            return #уже обработан

        #заготовка записи, чтобы избежать бесконечной рекурсии
        registry[obj_id] = {
            "id": obj_id,
            "name": current_obj._name, # ПРЯМОЙ ДОСТУП К PROTECTED (Нарушение инкапсуляции)
            "born_in": current_obj._born_in.isoformat(),
            "friends": [] #пока пусто, заполним id друзей
        }

        #рекурсивно обходим друзей
        friend_ids = []
        for friend in current_obj._friends:
            traverse(friend)
            friend_ids.append(str(id(friend)))
        registry[obj_id]["friends"] = friend_ids

    #Запускаем обход
    traverse(obj)
    # Результат: корневой ID и весь реестр
    payload = {
        "root_id": str(id(obj)),
        "objects": registry
    }
    return json.dumps(payload, indent=2)

def functional_decode(json_str: str) -> Person:
    #Восстанавливает граф объектов.
    #Использует cls.__new__ для обхода __init__.
    data = json.loads(json_str)
    registry_data = data["objects"]
    root_id = data["root_id"]
    
    # шаг 1: Создание "пустышки" объектов без вызова __init__
    # следовательно имеем ссылки на объекты еще до того, как мы заполним их данными
    instances = {}
    for obj_id in registry_data:
        #Создаем экземпляр без вызова конструктора.
        instance = Person.__new__(Person)
        instances[obj_id] = instance
    #2: Заполняем состояние и связываем ссылки
    for obj_id, obj_data in registry_data.items():
        person = instances[obj_id]
        
        #ручное восстановление атрибутов (Нарушение инкапсуляции)
        person._name = obj_data["name"]
        person._born_in = dt.datetime.fromisoformat(obj_data["born_in"])
        person._friends = [instances[fid] for fid in obj_data["friends"]]
    return instances[root_id]

# ПОДХОД 2: ООП СТИЛЬ  с МЕТОДАМИ ВНУТРИ
"""
КОММЕНТАРИЙ К ООП СТИЛЮ:

Особенности:
1. Инкапсуляция соблюдена (частично): Объект сам знает, как себя сохранить
Доступ к _name происходит внутри класса (self._name), что легально
2. Расширяемость: При наследовании можно переопределить методы to_dict/from_dict

Проблемы:
Single Responsibility Principle (SRP): Класс Person теперь отвечает и за бизнес-логику (дружба),
и за инфраструктурную логику (сериализация).
Проблема создания (Creation): Метод from_dict является фабричным методом
Ему все равно приходится использовать __new__, чтобы обойти __init__, если мы хотим точно восстановить состояние, а не создавать "нового" человека
"""

class SerializablePerson(Person):
    """
    Наследник Person, добавляющий методы сериализации
    Это позволяет "не нарушать" инкапсуляцию базового класса снаружи, а работать через методы расширения
    """
    
    def to_json(self) -> str:
        registry = {}
        self._serialize_recursive(registry)
        payload = {
            "root_id": str(id(self)),
            "objects": registry
        }
        return json.dumps(payload, indent=2)

    def _serialize_recursive(self, registry: Dict[str, Any]):
        my_id = str(id(self)) #внутренний метод для обхода графа
        if my_id in registry:
            return

        registry[my_id] = {
            "id": my_id,
            "name": self._name,     #легальный доступ внутри класса
            "born_in": self._born_in.isoformat(),
            "friends": []
        }

        friend_ids = []
        for friend in self._friends:
            if isinstance(friend, SerializablePerson): # Проверяем, умеет ли друг сериализоваться (если он тоже SerializablePerson)
                friend._serialize_recursive(registry)
                friend_ids.append(str(id(friend)))
            # Если друг - базовый Person, мы не можем вызвать у него serialize recursive.
            # проблема - смешивание типов. Здесь упростим и предположим, что все объекты нужного типа.
        registry[my_id]["friends"] = friend_ids

    @classmethod
    def from_json(cls, json_str: str) -> 'SerializablePerson':
        data = json.loads(json_str)
        registry_data = data["objects"]
        instances = {}
        # 1. Создание пустых объектов
        for obj_id in registry_data:
            instance = cls.__new__(cls)#используем __new__ самого класса (cls)
            instances[obj_id] = instance
        # 2. Заполнение
        for obj_id, obj_data in registry_data.items():
            inst = instances[obj_id]
            inst._fill_from_dict(obj_data, instances)
        return instances[data["root_id"]]

    def _fill_from_dict(self, data: Dict[str, Any], all_instances: Dict[str, Any]):
        #Приватный метод заполнения полей, скрытый от внешнего мира
        self._name = data["name"]
        self._born_in = dt.datetime.fromisoformat(data["born_in"])
        self._friends = [all_instances[fid] for fid in data["friends"]]

# ДЕМОНСТРАЦИЯ
def run_functional_demo():
    print("\n--- [ФУНКЦИОНАЛЬНЫЙ СТИЛЬ] ---")
    p1 = Person("Ivan", dt.datetime(2020, 4, 12))
    p2 = Person("Petr", dt.datetime(2021, 9, 27))
    p3 = Person("Sidor", dt.datetime(1990, 1, 1))
    
    # Создаем цикл: Ivan <-> Petr, Ivan -> Sidor 
    # Иван дружит с Петром и Сидором
    p1.add_friend(p2)
    p1.add_friend(p3) 
    print(f"Оригинал: {p1}, друзья: {p1._friends}")

    # 1. Encode
    encoded_json = functional_encode(p1)
    print(f"JSON (len): {len(encoded_json)} байт")
    # Сохраняем в файл
    with open("person_func.json", "w") as f:
        f.write(encoded_json)

    # 2. Decode
    with open("person_func.json", "r") as f:
        content = f.read()
        restored_p1 = functional_decode(content)

    print(f"Восстановлен: {restored_p1}, друзья: {restored_p1._friends}")
    print(f"Проверка цикла: restored.friends[0].friends[0] is restored? -> "
    f"{restored_p1._friends[0]._friends[0] is restored_p1}")

def run_oop_demo():
    print("\n--- [ООП СТИЛЬ] ---")
    # Используем наш расширенный класс
    sp1 = SerializablePerson("Neo", dt.datetime(1999, 3, 31))
    sp2 = SerializablePerson("Trinity", dt.datetime(1999, 4, 1))
    sp1.add_friend(sp2) # Циклическая связь создается внутри add_friend
    print(f"Оригинал: {sp1}, друзья: {sp1._friends}")

    # 1. Encode (вызов метода объекта)
    encoded_json = sp1.to_json()
    with open("person_oop.json", "w") as f:
        f.write(encoded_json)

    # 2. Decode (вызов метода класса)
    with open("person_oop.json", "r") as f:
        content = f.read()
        restored_sp1 = SerializablePerson.from_json(content)
    print(f"Восстановлен: {restored_sp1}, друзья: {restored_sp1._friends}")
    print(f"Проверка цикла: {restored_sp1._friends[0]._friends[0] is restored_sp1}")

if __name__ == "__main__":
    run_functional_demo()
    run_oop_demo()