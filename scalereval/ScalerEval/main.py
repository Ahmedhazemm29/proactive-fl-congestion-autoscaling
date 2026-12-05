
import time
import os
import asyncio
from base_module import end_env, init_env, register_scaler
from config.exp_config import Config
from load.load import LoadInjector
from eval import collect_metrics, score_run
from utils.run_folder import new_run, finish_run, fail_run

async def performance_comparison_flow():
    config = Config()
    for benchmark in ['hipster', 'sockshop']:
        for scaler in ['None','KHPA-20', 'KHPA-50', 'KHPA-80', 'Showar', 'PBScaler']:
            config.select_benchmark = benchmark
            config.select_scaler = scaler

            # each run gets its own result folder (utils/run_folder.py)
            run_id, run_dir = new_run(config)

            # init microservices
            init_env(config)

            # register autoscaler
            scaler, task = register_scaler(config)

            # inject workload
            load_injector = LoadInjector(config, run_dir)
            await load_injector.inject()

            # collect metrics
            collect_metrics(config, run_dir)

            # cancel autoscaler
            scaler.cancel()
            if task != None:
                await task

            # stop microservices
            end_env(config)

            # save the 4 scores and mark the run finished in its run_info.json
            finish_run(run_dir, score_run(run_dir, config.benchmarks[config.select_benchmark]['SLA']))
            time.sleep(60)


async def performance_eval_flow():
    config = Config()
    
    # 0. Result folder: this run's own folder tmp/.../{run_id}/ with its run_info.json
    run_id, run_dir = new_run(config)

    try:
        # 1. Benchmark Initialization
        init_env(config)            # Creates the namespaces, deploys ONline boutique (our application) and the Istio rules, then waits until all pods (K8s) are ready

        # 2. Scaler Registration
        scaler, task = register_scaler(config)

        # 3. Workload Injection
        load_injector = LoadInjector(config, run_dir)    # sends in the fake users using the tool named Locust
        await load_injector.inject()

        # 4. Metric Collection
        collect_metrics(config, run_dir)  # Pulls everything from Prometheues and saves it as a CSV

        # cancel autoscaler
        scaler.cancel()         # stop the autoscaler
        if task != None:
            await task

        # stop microservices
        end_env(config)         # cleanup , wipes cache
    except BaseException as e:
        # the run did not finish: mark it as failed in its run_info.json
        fail_run(run_dir, str(e) or type(e).__name__)
        raise

    return run_dir


    # 5. Performance Assessment
    # It reads the saved CSVs and prints SVR, SR and CPU/memory cost
def eval(run_dir):
    config = Config()
    print(f'evaluate {config.select_scaler}')
    scores = score_run(run_dir, config.benchmarks[config.select_benchmark]['SLA'])
    print(f"SLO violation rate: {scores['sla_violation_rate']:.3f}")
    print(f"success rate: {scores['success_rate']:.3f}")
    print(f"CPU usage: {scores['cpu_score']:.3f}, Memory usage: {scores['memory_score']:.3f} MB")
    print('*' *100)
    # save the 4 scores and mark the run finished in its run_info.json
    finish_run(run_dir, scores)


def clear_environment():
    config = Config()
    end_env(config)


async def main():
    run_dir = await performance_eval_flow()
    # await performance_comparison_flow()
    return run_dir
        

if __name__ == '__main__':
    run_dir = asyncio.run(main())
    eval(run_dir)
    # clear_environment()
