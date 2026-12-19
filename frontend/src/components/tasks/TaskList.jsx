import TaskCard from './TaskCard';
import EmptyState from '../common/EmptyState';
import { getTaskId } from '../../utils/tasks';

export default function TaskList({ tasks = [], onSelectTask, selectedTaskId, usersByKey = {} }) {
  if (tasks.length === 0) {
    return <EmptyState message="No tasks match the current filters." />;
  }

  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
      {tasks.map((task) => {
        const taskId = getTaskId(task);
        return (
          <TaskCard
            key={taskId}
            task={task}
            onClick={() => onSelectTask(task)}
            selected={selectedTaskId === taskId}
            usersByKey={usersByKey}
          />
        );
      })}
    </div>
  );
}
