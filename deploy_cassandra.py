import os
import sys
import subprocess
import time
import argparse
from enum import Enum

class NodeType(Enum):
    SEED = ("seed", "cassandra-seed")
    NODE2 = ("node2", "cassandra-node2")
    NODE3 = ("node3", "cassandra-node3")
    
    def __init__(self, node_id: str, container_name: str):
        self.node_id = node_id
        self.container_name = container_name


class DockerCassandraClusterDeployer:
    """
    Deployer dla klastra Cassandra 5.0 z obsługą 3 węzłów.
    """
    
    NODE_ORDER = [NodeType.SEED, NodeType.NODE2, NodeType.NODE3]

    def __init__(self, compose_file: str | None = None):
        if compose_file:
            self.COMPOSE_FILE = compose_file
        else:
            self.COMPOSE_FILE = self._get_default_compose_file()
        
        print(f"📁 Using compose file: {self.COMPOSE_FILE}")

    def _get_default_compose_file(self) -> str:
        """Znajdź plik docker-compose.yml"""
        search_paths = [
            os.path.join(os.path.dirname(__file__), "resources", "docker", "docker-compose.yml"),
            os.path.join(os.path.dirname(__file__), "..", "resources", "docker", "docker-compose.yml"),
            os.path.join(os.path.dirname(__file__), "docker-compose.yml"),
            "docker-compose.yml",
        ]
        
        for path in search_paths:
            if os.path.exists(path):
                return os.path.abspath(path)

        raise FileNotFoundError(
            f"Nie znaleziono pliku docker-compose.yml.\n"
            f"Sprawdzono:\n" + "\n".join(f"  - {p}" for p in search_paths)
        )

    def _run_docker_command(self, args: list[str], env: dict[str, str] | None = None, 
                            check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
        """Uruchom polecenie Docker"""
        full_env = os.environ.copy()
        if env:
            full_env.update(env)
        
        return subprocess.run(
            args,
            env=full_env,
            check=check,
            capture_output=capture,
            text=True
        )

    def _get_container_status(self, container_name: str) -> str | None:
        """Sprawdź status kontenera"""
        try:
            result = self._run_docker_command(
                ['docker', 'inspect', '-f', '{{.State.Status}}', container_name],
                capture=True,
                check=False
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except Exception:
            pass
        return None

    def _get_container_health(self, container_name: str) -> str | None:
        """Sprawdź health status kontenera"""
        try:
            result = self._run_docker_command(
                ['docker', 'inspect', '-f', '{{.State.Health.Status}}', container_name],
                capture=True,
                check=False
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except Exception:
            pass
        return None

    def is_node_running(self, node_type: NodeType) -> bool:
        """Sprawdź czy węzeł jest uruchomiony"""
        status = self._get_container_status(node_type.container_name)
        return status == "running"

    def is_node_healthy(self, node_type: NodeType) -> bool:
        """Sprawdź czy węzeł jest zdrowy"""
        health = self._get_container_health(node_type.container_name)
        return health == "healthy"

    def get_node_logs(self, node_type: NodeType, tail: int = 50) -> str:
        """Pobierz logi kontenera"""
        try:
            result = self._run_docker_command(
                ['docker', 'logs', '--tail', str(tail), node_type.container_name],
                capture=True,
                check=False
            )
            return result.stdout or result.stderr or "(no output)"
        except Exception as e:
            return f"Error getting logs: {e}"

    def wait_for_node_healthy(self, node_type: NodeType, max_retries: int = 60, 
                               interval: int = 5) -> bool:
        """Czekaj aż węzeł będzie zdrowy"""
        container = node_type.container_name
        print(f"\n⏳ Waiting for {container} to be healthy...")
        
        restart_count = 0
        last_status = None
        
        for i in range(max_retries):
            status = self._get_container_status(container)
            health = self._get_container_health(container)
            
            # Wykryj restarty
            if last_status == "running" and status != "running":
                restart_count += 1
                print(f"  ⚠️ Container restarted (count: {restart_count})")
                
                if restart_count >= 3:
                    print(f"  ❌ Too many restarts! Checking logs...")
                    print(self.get_node_logs(node_type, tail=30))
                    return False
            
            last_status = status
            
            if status != "running":
                print(f"  ⚠️ Container status: {status}")
                if status == "exited":
                    print(f"  ❌ Container exited! Logs:")
                    print(self.get_node_logs(node_type, tail=30))
                    return False
            elif health == "healthy":
                print(f"  ✅ {container} is healthy!")
                return True
            else:
                print(f"  Status: {status}, Health: {health} (attempt {i+1}/{max_retries})")
            
            time.sleep(interval)

        print(f"  ❌ {container} did not become healthy in time")
        print("  📋 Last logs:")
        print(self.get_node_logs(node_type, tail=20))
        return False

    def wait_for_seed_ready(self, max_retries: int = 30, interval: int = 5) -> bool:
        """Czekaj aż seed będzie gotowy do przyjęcia nowych węzłów"""
        print("\n⏳ Waiting for seed to be ready for new nodes...")
        
        for i in range(max_retries):
            try:
                result = self._run_docker_command(
                    ['docker', 'exec', 'cassandra-seed', 'nodetool', 'status'],
                    capture=True,
                    check=False
                )
                
                if result.returncode == 0 and 'UN' in result.stdout:
                    print("  ✅ Seed is ready!")
                    return True
                    
                print(f"  Waiting... (attempt {i+1}/{max_retries})")
            except Exception as e:
                print(f"  ⚠️ Error: {e}")
            
            time.sleep(interval)
        
        return False

    def start_node(self, node_type: NodeType) -> bool:
        """Uruchom pojedynczy węzeł"""
        container = node_type.container_name
        
        # Sprawdź czy już działa
        if self.is_node_running(node_type):
            print(f"ℹ️ {container} is already running")
            if self.is_node_healthy(node_type):
                print(f"  ✅ And it's healthy!")
                return True
            else:
                print(f"  ⏳ Waiting for it to become healthy...")
                return self.wait_for_node_healthy(node_type)
        
        print(f"\n🚀 Starting {container}...")
        
        try:
            self._run_docker_command([
                'docker', 'compose',
                '-f', self.COMPOSE_FILE,
                'up', '-d', container
            ])
            
            return self.wait_for_node_healthy(node_type)
            
        except subprocess.CalledProcessError as e:
            print(f"❌ Failed to start {container}: {e}")
            return False

    def run_migrations(self) -> bool:
        """Uruchom migracje schematu"""
        print("\n📝 Running database migrations...")
        
        try:
            self._run_docker_command([
                'docker', 'compose',
                '-f', self.COMPOSE_FILE,
                '--profile', 'init',
                'up', '-d', 'cassandra-init'
            ])
            
            print("⏳ Waiting for migrations to complete...")
            
            for i in range(120):
                try:
                    result = self._run_docker_command(
                        ['docker', 'inspect', '-f', 
                         '{{.State.Status}}:{{.State.ExitCode}}', 
                         'cassandra-init'],
                        capture=True,
                        check=False
                    )
                    
                    if result.returncode != 0:
                        time.sleep(2)
                        continue
                    
                    status_info = result.stdout.strip()
                    if ':' not in status_info:
                        time.sleep(2)
                        continue
                    
                    status, exit_code = status_info.split(':')
                    
                    if status == 'exited':
                        if exit_code == '0':
                            print("✅ Migrations completed successfully!")
                            self._show_migration_logs()
                            return True
                        else:
                            print(f"❌ Migrations failed with exit code {exit_code}")
                            self._show_migration_logs(error=True)
                            return False
                    
                    if i % 10 == 0:
                        print(f"  Still running... (attempt {i+1})")
                        
                except Exception as e:
                    print(f"⚠️ Error checking migration status: {e}")
                
                time.sleep(5)
            
            print("❌ Migrations did not complete in time")
            return False
            
        except subprocess.CalledProcessError as e:
            print(f"❌ Failed to start migrations: {e}")
            return False

    def _show_migration_logs(self, error: bool = False):
        """Pokaż logi migracji"""
        try:
            result = self._run_docker_command(
                ['docker', 'logs', '--tail', '50', 'cassandra-init'],
                capture=True,
                check=False
            )
            print("\n📋 Migration logs:")
            print(result.stdout or result.stderr or "(no output)")
        except Exception:
            pass

    def show_cluster_status(self):
        """Pokaż status klastra"""
        print("\n📊 Cluster Status:")
        print("=" * 50)
        
        for node_type in self.NODE_ORDER:
            container = node_type.container_name
            status = self._get_container_status(container) or "not found"
            health = self._get_container_health(container) or "N/A"
            
            icon = "✅" if health == "healthy" else "⏳" if status == "running" else "❌"
            print(f"  {icon} {container}: {status} (health: {health})")
        
        if self.is_node_healthy(NodeType.SEED):
            print("\n📊 Nodetool Status:")
            print("-" * 50)
            try:
                result = self._run_docker_command(
                    ['docker', 'exec', 'cassandra-seed', 'nodetool', 'status'],
                    capture=True,
                    check=False
                )
                print(result.stdout or "(no output)")
            except Exception as e:
                print(f"  Could not get nodetool status: {e}")

    def deploy_cluster(self, num_nodes: int = 1, run_migrations: bool = True):
        """Wdróż klaster Cassandra z określoną liczbą węzłów."""
        print(f"\n🚀 Deploying Cassandra cluster with {num_nodes} node(s)")
        print("=" * 50)
        
        if num_nodes < 1 or num_nodes > 3:
            print(f"❌ Number of nodes must be between 1 and 3 (got {num_nodes})")
            return False
            
        nodes_to_start = self.NODE_ORDER[:num_nodes]
        
        for i, node_type in enumerate(nodes_to_start):
            is_first = (i == 0)
            
            if not is_first:
                print(f"\n⏳ Waiting 30s before starting next node (gossip stabilization)...")
                time.sleep(30)
                
                if not self.wait_for_seed_ready(max_retries=12, interval=5):
                    print("⚠️ Seed may not be fully ready, but continuing...")
            
            if not self.start_node(node_type):
                print(f"\n❌ Failed to start {node_type.node_id}. Aborting.")
                return False
            
            if is_first and run_migrations:
                if not self.run_migrations():
                    print("\n⚠️ Migrations failed, but continuing...")
        
        self.show_cluster_status()
        print("\n✅ Cluster deployment complete!")
        return True

    def add_node(self):
        """Dodaj następny węzeł do klastra"""
        for node_type in self.NODE_ORDER:
            if not self.is_node_running(node_type):
                print(f"\n➕ Adding {node_type.node_id} to the cluster...")
                
                if node_type != NodeType.SEED:
                    print("⏳ Waiting 30s for gossip stabilization...")
                    time.sleep(30)
                    self.wait_for_seed_ready(max_retries=12, interval=5)
                
                if self.start_node(node_type):
                    self.show_cluster_status()
                    return True
                return False
        
        print("ℹ️ All nodes are already running!")
        self.show_cluster_status()
        return True

    def stop_cluster(self, remove_volumes: bool = False):
        """Zatrzymaj cały klaster"""
        print("\n🛑 Stopping Cassandra cluster...")
        
        cmd = [
            'docker', 'compose',
            '-f', self.COMPOSE_FILE,
            '--profile', 'init',
            'down'
        ]
        
        if remove_volumes:
            cmd.append('-v')
            print("⚠️ Volumes will be removed!")
        
        self._run_docker_command(cmd, check=False)
        print("✅ Cluster stopped")

    def show_logs(self, node: str = "all", tail: int = 50):
        """Pokaż logi węzłów"""
        if node == "all":
            for node_type in self.NODE_ORDER:
                if self.is_node_running(node_type):
                    print(f"\n📋 Logs for {node_type.container_name}:")
                    print("-" * 50)
                    print(self.get_node_logs(node_type, tail))
        else:
            for node_type in self.NODE_ORDER:
                if node_type.node_id == node or node_type.container_name == node:
                    print(f"\n📋 Logs for {node_type.container_name}:")
                    print(self.get_node_logs(node_type, tail))
                    return
            print(f"❌ Node '{node}' not found")


def main():
    parser = argparse.ArgumentParser(
        description='Cassandra 5.0 Cluster Deployer (supports 1-3 nodes)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python deployer.py deploy              # Deploy seed node with migrations
  python deployer.py deploy --nodes 3    # Deploy 3-node cluster
  python deployer.py add                 # Add next node to cluster
  python deployer.py status              # Show cluster status
  python deployer.py logs                # Show all logs
  python deployer.py stop                # Stop cluster
  python deployer.py stop --clean        # Stop and remove data
        """
    )
    
    parser.add_argument(
        'action',
        choices=['deploy', 'add', 'status', 'stop', 'migrate', 'logs'],
        help='Action to perform'
    )
    
    parser.add_argument(
        '--nodes', '-n',
        type=int,
        default=1,
        choices=[1, 2, 3],
        help='Number of nodes to deploy (default: 1)'
    )
    
    parser.add_argument(
        '--no-migrations',
        action='store_true',
        help='Skip running migrations'
    )
    
    parser.add_argument(
        '--clean',
        action='store_true',
        help='Remove volumes when stopping'
    )
    
    parser.add_argument(
        '--compose-file', '-f',
        help='Path to docker-compose.yml'
    )
    
    parser.add_argument(
        '--node',
        default='all',
        help='Node to show logs for (default: all)'
    )
    
    parser.add_argument(
        '--tail', '-t',
        type=int,
        default=50,
        help='Number of log lines to show (default: 50)'
    )

    args = parser.parse_args()

    try:
        # Instancjonowanie deployera bez pliku .env
        deployer = DockerCassandraClusterDeployer(
            compose_file=args.compose_file
        )
        
        if args.action == 'deploy':
            deployer.deploy_cluster(
                num_nodes=args.nodes,
                run_migrations=not args.no_migrations
            )
        
        elif args.action == 'add':
            deployer.add_node()
        
        elif args.action == 'status':
            deployer.show_cluster_status()
        
        elif args.action == 'stop':
            deployer.stop_cluster(remove_volumes=args.clean)
        
        elif args.action == 'migrate':
            if deployer.is_node_healthy(NodeType.SEED):
                deployer.run_migrations()
            else:
                print("❌ Seed node must be healthy to run migrations")
                sys.exit(1)
        
        elif args.action == 'logs':
            deployer.show_logs(node=args.node, tail=args.tail)
                
    except FileNotFoundError as e:
        print(f"❌ {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n\n⚠️ Interrupted by user")
        sys.exit(130)


if __name__ == '__main__':
    main()