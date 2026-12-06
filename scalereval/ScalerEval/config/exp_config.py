class Config:
    def __init__(self):
        self.select_benchmark = 'online-boutique'
        self.select_scaler = 'None' # [None, KHPA-20, KHPA-50, KHPA-80, Showar, PBScaler], Soon we add our model (BiGRU)
        self.locust_exp_name = 'wiki'
        self.locust_exp_time = 1200
        self.locust_load_dist = '1'
        # Load size: Locust's user count is the Wikipedia trace times this scale factor.
        # None = the benchmark's default, the first entry of its 'load_sizes' below.
        self.locust_load_scale = None

        # Prometheus config
        self.prom_url=f'http://192.168.49.2:30001'

        # Kubernetes config
        self.kube_config = './config/kube.yaml'

        # benchmark config
        self.benchmarks = {
            'online-boutique': {
                'entry': 'http://192.168.49.2:30348', # check the port of istio-ingress-gateway
                'deploy_path': './benchmarks/online-boutique/online-boutique.yaml',
                'istio_yaml': './benchmarks/online-boutique/istio-manifests.yaml',
                'namespace': 'online-boutique',
                'SLA': 500,
                # Load sizes the UI offers, scale factor: label. The first is the default.
                # Peaks: computed from load/online-boutique/wiki.csv as its locustfile does.
                'load_sizes': {
                    0.3: '×0.3 (repo code, peak 444 users)',
                    0.5: '×0.5 (paper results, peak 740 users)'
                }
            },
            'sockshop': {
                'entry': 'http://192.168.49.2:30348', # check the port of istio-ingress-gateway
                'deploy_path': './benchmarks/sockshop/sockshop.yaml',
                'istio_yaml': './benchmarks/sockshop/istio-manifests.yaml',
                'namespace': 'sockshop',
                'SLA': 500,
                # its locustfile has a fixed scale factor of 0.2, so there is no choice
                'load_sizes': {
                    0.2: '×0.2 (repo code, peak 296 users)'
                }
            }
        }