<?php
/**
 * WordPress Admin Interface & AJAX Controller for SEOPILOT – AI SEO ANALYZER.
 *
 * Sidebar sections:
 * - Overview
 * - SEO Analysis
 * - SEO Issues
 * - Reports
 * - AI Recommendations
 * - AI Tools
 * - Credits
 * - Account Connection
 * - Settings
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class SEOPilot_Admin {

	/** @var SEOPilot_API */
	private $api;

	/** @var SEOPilot_Reports */
	private $reports;

	public function __construct( SEOPilot_API $api, SEOPilot_Reports $reports ) {
		$this->api     = $api;
		$this->reports = $reports;
	}

	public function init() {
		add_action( 'admin_menu', array( $this, 'register_menu' ) );
		add_action( 'admin_enqueue_scripts', array( $this, 'enqueue_assets' ) );

		// Secure WordPress AJAX endpoints (keeps API key strictly server-side in PHP)
		$ajax_actions = array(
			'seopilot_status'             => 'ajax_status',
			'seopilot_analyze'            => 'ajax_analyze',
			'seopilot_reports'            => 'ajax_reports',
			'seopilot_connect'            => 'ajax_connect',
			'seopilot_disconnect'         => 'ajax_disconnect',
			'seopilot_ai_recommendations' => 'ajax_ai_recommendations',
			'seopilot_ai_optimization'    => 'ajax_ai_optimization',
			'seopilot_ai_content'         => 'ajax_ai_content',
			'seopilot_credits'            => 'ajax_credits',
			'seopilot_save_settings'      => 'ajax_save_settings',
		);

		foreach ( $ajax_actions as $action => $method ) {
			add_action( 'wp_ajax_' . $action, array( $this, $method ) );
		}
	}

	public function register_menu() {
		add_menu_page(
			'SEOPilot – AI SEO Analyzer',
			'SEOPilot',
			'manage_options',
			'seopilot-seo-analyzer',
			array( $this, 'render_app' ),
			'dashicons-chart-line',
			58
		);
	}

	public function enqueue_assets( $hook ) {
		if ( 'toplevel_page_seopilot-seo-analyzer' !== $hook ) {
			return;
		}

		wp_enqueue_style(
			'seopilot-admin-css',
			SEOPILOT_PLUGIN_URL . 'assets/css/seopilot-admin.css',
			array(),
			SEOPILOT_VERSION
		);

		wp_enqueue_script(
			'seopilot-admin-js',
			SEOPILOT_PLUGIN_URL . 'assets/js/seopilot-admin.js',
			array(),
			SEOPILOT_VERSION,
			true
		);

		$status = $this->api->get_verified_status( false );

		wp_localize_script(
			'seopilot-admin-js',
			'SEOPilotConfig',
			array(
				'ajaxUrl'         => admin_url( 'admin-ajax.php' ),
				'downloadBaseUrl' => admin_url( 'admin-post.php?action=seopilot_download_report&_wpnonce=' . wp_create_nonce( 'seopilot_download_report' ) ),
				'nonce'           => wp_create_nonce( 'seopilot_ajax_nonce' ),
				'siteUrl'         => home_url(),
				'siteName'        => get_bloginfo( 'name' ),
				'apiBaseUrl'      => $this->api->get_api_base_url(),
				'webUrl'          => $this->api->get_web_url(),
				'upgradeUrl'      => $this->api->get_web_url() . '/billing',
				'hasApiKey'       => $this->api->has_api_key(),
				'maskedApiKey'    => $this->api->get_masked_api_key(),
				'initialStatus'   => $status,
				'cachedReports'   => $this->reports->get_cached_reports(),
				'upgradeMessage'  => 'Unlock AI-powered SEO features by creating a SEOPilot account and subscribing to a Professional or Business plan.',
			)
		);
	}

	private function guard_ajax() {
		if ( ! current_user_can( 'manage_options' ) ) {
			wp_send_json_error( array( 'message' => 'Insufficient WordPress permissions.' ), 403 );
		}
		check_ajax_referer( 'seopilot_ajax_nonce', 'nonce' );
	}

	public function ajax_status() {
		$this->guard_ajax();
		$status = $this->api->get_verified_status( true );
		wp_send_json_success(
			array(
				'status'       => $status,
				'hasApiKey'    => $this->api->has_api_key(),
				'maskedApiKey' => $this->api->get_masked_api_key(),
			)
		);
	}

	public function ajax_analyze() {
		$this->guard_ajax();
		$target_url = isset( $_POST['site_url'] ) ? esc_url_raw( wp_unslash( $_POST['site_url'] ) ) : home_url();
		$max_pages  = isset( $_POST['max_pages'] ) ? intval( $_POST['max_pages'] ) : 5;

		$status = $this->api->get_verified_status( false );
		if ( ! empty( $status['connected'] ) && 'premium' === ( $status['mode'] ?? '' ) ) {
			$result = $this->api->run_premium_analysis( $target_url, $max_pages );
		} else {
			// Free WordPress users require ZERO login or API key!
			$result = $this->api->run_free_analysis( $target_url, min( 5, $max_pages ) );
		}

		if ( is_wp_error( $result ) ) {
			wp_send_json_error( array( 'message' => $result->get_error_message() ), 400 );
		}

		if ( ! empty( $result['report'] ) ) {
			$this->reports->cache_report( $result['report'] );
		}

		wp_send_json_success( $result );
	}

	public function ajax_reports() {
		$this->guard_ajax();
		$status = $this->api->get_verified_status( false );
		if ( ! empty( $status['connected'] ) && 'premium' === ( $status['mode'] ?? '' ) ) {
			$result = $this->api->get_premium_reports();
		} else {
			$result = $this->api->get_free_reports();
		}

		if ( is_wp_error( $result ) ) {
			wp_send_json_success(
				array(
					'reports' => $this->reports->get_cached_reports(),
					'notice'  => $result->get_error_message(),
				)
			);
		}

		if ( ! empty( $result['reports'] ) && is_array( $result['reports'] ) ) {
			foreach ( $result['reports'] as $rep ) {
				$this->reports->cache_report( $rep );
			}
		}

		wp_send_json_success( $result );
	}

	public function ajax_connect() {
		$this->guard_ajax();
		$api_key = isset( $_POST['api_key'] ) ? sanitize_text_field( wp_unslash( $_POST['api_key'] ) ) : '';
		$result  = $this->api->connect_account( $api_key );

		if ( is_wp_error( $result ) ) {
			wp_send_json_error( array( 'message' => $result->get_error_message() ), 400 );
		}

		$status = $this->api->get_verified_status( true );
		wp_send_json_success(
			array(
				'connection'   => $result,
				'status'       => $status,
				'hasApiKey'    => $this->api->has_api_key(),
				'maskedApiKey' => $this->api->get_masked_api_key(),
			)
		);
	}

	public function ajax_disconnect() {
		$this->guard_ajax();
		$result = $this->api->disconnect_account();
		$status = $this->api->get_verified_status( true );
		wp_send_json_success(
			array(
				'result'       => $result,
				'status'       => $status,
				'hasApiKey'    => false,
				'maskedApiKey' => '',
			)
		);
	}

	public function ajax_ai_recommendations() {
		$this->guard_ajax();
		$site_url  = isset( $_POST['site_url'] ) ? esc_url_raw( wp_unslash( $_POST['site_url'] ) ) : home_url();
		$report_id = isset( $_POST['report_id'] ) ? sanitize_text_field( wp_unslash( $_POST['report_id'] ) ) : '';
		$issues    = array();
		if ( ! empty( $_POST['issues'] ) ) {
			$decoded = json_decode( wp_unslash( $_POST['issues'] ), true );
			if ( is_array( $decoded ) ) {
				$issues = $decoded;
			}
		}

		$result = $this->api->run_ai_recommendations( $site_url, $report_id, $issues );
		if ( is_wp_error( $result ) ) {
			wp_send_json_error( array( 'message' => $result->get_error_message() ), 403 );
		}
		wp_send_json_success( $result );
	}

	public function ajax_ai_optimization() {
		$this->guard_ajax();
		$payload = array(
			'site_url'                 => esc_url_raw( wp_unslash( $_POST['site_url'] ?? home_url() ) ),
			'page_url'                 => esc_url_raw( wp_unslash( $_POST['page_url'] ?? home_url() ) ),
			'current_title'            => sanitize_text_field( wp_unslash( $_POST['current_title'] ?? '' ) ),
			'current_meta_description' => sanitize_textarea_field( wp_unslash( $_POST['current_meta_description'] ?? '' ) ),
			'content_excerpt'          => sanitize_textarea_field( wp_unslash( $_POST['content_excerpt'] ?? '' ) ),
			'focus_keyword'            => sanitize_text_field( wp_unslash( $_POST['focus_keyword'] ?? '' ) ),
			'issues'                   => array(),
		);
		$result = $this->api->run_ai_optimization( $payload );
		if ( is_wp_error( $result ) ) {
			wp_send_json_error( array( 'message' => $result->get_error_message() ), 403 );
		}
		wp_send_json_success( $result );
	}

	public function ajax_ai_content() {
		$this->guard_ajax();
		$payload = array(
			'site_url'        => esc_url_raw( wp_unslash( $_POST['site_url'] ?? home_url() ) ),
			'topic'           => sanitize_text_field( wp_unslash( $_POST['topic'] ?? '' ) ),
			'current_content' => sanitize_textarea_field( wp_unslash( $_POST['current_content'] ?? '' ) ),
			'target_audience' => sanitize_text_field( wp_unslash( $_POST['target_audience'] ?? '' ) ),
		);
		$result = $this->api->run_ai_content_suggestions( $payload );
		if ( is_wp_error( $result ) ) {
			wp_send_json_error( array( 'message' => $result->get_error_message() ), 403 );
		}
		wp_send_json_success( $result );
	}

	public function ajax_credits() {
		$this->guard_ajax();
		$result = $this->api->get_credits();
		if ( is_wp_error( $result ) ) {
			wp_send_json_error( array( 'message' => $result->get_error_message() ), 403 );
		}
		wp_send_json_success( $result );
	}

	public function ajax_save_settings() {
		$this->guard_ajax();
		$api_url = isset( $_POST['api_url'] ) ? esc_url_raw( wp_unslash( $_POST['api_url'] ) ) : '';
		$web_url = isset( $_POST['web_url'] ) ? esc_url_raw( wp_unslash( $_POST['web_url'] ) ) : '';

		if ( ! empty( $api_url ) ) {
			update_option( 'seopilot_api_url', untrailingslashit( $api_url ) );
		}
		if ( ! empty( $web_url ) ) {
			update_option( 'seopilot_web_url', untrailingslashit( $web_url ) );
		}
		delete_transient( 'seopilot_verified_status' );

		wp_send_json_success(
			array(
				'message'    => 'SEOPilot plugin settings saved.',
				'apiBaseUrl' => $this->api->get_api_base_url(),
				'webUrl'     => $this->api->get_web_url(),
			)
		);
	}

	/**
	 * Render the SEOPilot WordPress Admin shell (populated dynamically by seopilot-admin.js).
	 */
	public function render_app() {
		if ( ! current_user_can( 'manage_options' ) ) {
			wp_die( 'Unauthorized' );
		}
		?>
		<div class="wrap seopilot-wp-wrap">
			<div id="seopilot-wp-app" class="sp-wp-shell">
				<aside class="sp-wp-sidebar">
					<div class="sp-wp-brand">
						<span class="sp-wp-brand-badge">SP</span>
						<div>
							<strong>SEO<span>Pilot</span></strong>
							<small>AI SEO Analyzer</small>
						</div>
					</div>

					<div class="sp-wp-plan-pill" id="sp-sidebar-plan-pill">
						<span class="sp-dot"></span>
						<span id="sp-sidebar-plan-label">Free Mode (No Login)</span>
					</div>

					<nav class="sp-wp-nav" aria-label="SEOPilot Navigation">
						<button type="button" class="sp-nav-item active" data-tab="overview">
							<span class="dashicons dashicons-dashboard"></span> Overview
						</button>
						<button type="button" class="sp-nav-item" data-tab="analysis">
							<span class="dashicons dashicons-search"></span> SEO Analysis
						</button>
						<button type="button" class="sp-nav-item" data-tab="issues">
							<span class="dashicons dashicons-warning"></span> SEO Issues
						</button>
						<button type="button" class="sp-nav-item" data-tab="reports">
							<span class="dashicons dashicons-media-spreadsheet"></span> Reports
						</button>

						<div class="sp-nav-divider">PREMIUM AI SUITE</div>

						<button type="button" class="sp-nav-item sp-ai-nav" data-tab="ai-recommendations">
							<span class="dashicons dashicons-lightbulb"></span> AI Recommendations
							<span class="sp-lock-badge" data-lock-badge>PRO</span>
						</button>
						<button type="button" class="sp-nav-item sp-ai-nav" data-tab="ai-tools">
							<span class="dashicons dashicons-admin-tools"></span> AI Tools
							<span class="sp-lock-badge" data-lock-badge>PRO</span>
						</button>
						<button type="button" class="sp-nav-item sp-ai-nav" data-tab="credits">
							<span class="dashicons dashicons-awards"></span> Credits
							<span class="sp-lock-badge" data-lock-badge>PRO</span>
						</button>

						<div class="sp-nav-divider">ACCOUNT &amp; CONFIG</div>

						<button type="button" class="sp-nav-item" data-tab="connection">
							<span class="dashicons dashicons-admin-network"></span> Account Connection
						</button>
						<button type="button" class="sp-nav-item" data-tab="settings">
							<span class="dashicons dashicons-admin-generic"></span> Settings
						</button>
					</nav>
				</aside>

				<main class="sp-wp-main">
					<header class="sp-wp-topbar">
						<div>
							<h1 id="sp-page-title">Overview</h1>
							<p id="sp-page-subtitle">Analyze your WordPress website with SEOPilot — no login required for standard SEO audits.</p>
						</div>
						<div class="sp-topbar-right">
							<div id="sp-topbar-credits" class="sp-credits-chip" style="display:none;">
								Credits: <strong id="sp-topbar-credits-val">0</strong>
							</div>
							<button type="button" id="sp-quick-analyze-btn" class="sp-btn sp-btn-primary">
								Run SEO Analysis
							</button>
						</div>
					</header>

					<div id="sp-global-notice" class="sp-notice" style="display:none;"></div>

					<div id="sp-tab-content" class="sp-wp-content">
						<div class="sp-loading">Loading SEOPilot workspace...</div>
					</div>
				</main>
			</div>
		</div>
		<?php
	}
}
