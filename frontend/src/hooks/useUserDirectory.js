import { useEffect, useState } from 'react';
import { getUsers } from '../services/api';

let usersPromise = null;

const fetchUsers = () => {
  if (!usersPromise) {
    usersPromise = getUsers()
      .then((res) => (Array.isArray(res.data) ? res.data : []))
      .catch((err) => {
        usersPromise = null;
        throw err;
      });
  }
  return usersPromise;
};

export default function useUserDirectory() {
  const [users, setUsers] = useState([]);
  const [usersByKey, setUsersByKey] = useState({});

  useEffect(() => {
    let cancelled = false;
    fetchUsers()
      .then((list) => {
        if (cancelled) return;
        const map = {};
        const firstNameCounts = {};
        list.forEach((user) => {
          if (!user) return;
          const id = String(user.id || '').toLowerCase();
          const name = String(user.name || '').toLowerCase();
          if (id) map[id] = user;
          if (name) {
            map[name] = user;
            const first = name.split(/\s+/)[0];
            if (first) firstNameCounts[first] = (firstNameCounts[first] || 0) + 1;
          }
          const email = String(user.email || '').toLowerCase();
          if (email) map[email] = user;
        });
        list.forEach((user) => {
          if (!user) return;
          const name = String(user.name || '').toLowerCase();
          const first = name.split(/\s+/)[0];
          if (first && firstNameCounts[first] === 1) map[first] = user;
        });
        setUsers(list);
        setUsersByKey(map);
      })
      .catch(() => {
        if (!cancelled) {
          setUsers([]);
          setUsersByKey({});
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { users, usersByKey };
}
