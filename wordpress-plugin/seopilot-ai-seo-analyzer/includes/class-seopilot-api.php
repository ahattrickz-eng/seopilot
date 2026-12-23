<?php
/**
 * SEOPilot FastAPI Backend HTTP Client.
 *
 * Security guarantees:
 * - API key is stored server-side in wp_options and NEVER exposed to browser JavaScript.
 * - Main SEOPilot account passwords are NEVER requested or stored.
 * - Subscription plan & permissions are ALWAYS determined by the FastAPI backend.
 * - Free users use restricted public endpoints without creating an account or signing in.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class SEOPilot_API {

	/**
	 * Retrieve configured FastAPI base URL (e.g. https://api.seopilot.com/api).
	 */
	public function get_api_base_url() {
		$url = get_option( 'seopilot_api_url', SEOPILOT_DEFAULT_API_URL );
		return untrailingslashit( esc_url_raw( $url ) );
	}

	/**
	 * Retrieve configured SEOPilot SaaS website URL for Upgrade links.
	 */
	public function get_web_url() {
		$url = get_option( 'seopilot_web_url', SEOPILOT_DEFAULT_WEB_URL );
		return untrailingslashit( esc_url_raw( $url ) );
	}

	/**
	 * Retrieve or lazily create a unique anonymous site identifier for Free report storage.
	 */
	public function get_site_id() {
		$site_id = get_option( 'seopilot_site_id', '' );
		if ( empty( $site_id ) ) {
			$site_id = wp_generate_uuid4();
			update_option( 'seopilot_site_id', $site_id, false );
		}
		return $site_id;
	}

	/**
	 * Retrieve stored API key (server-side only; never sent to frontend JS).
	 */
	private function get_api_key() {
		return trim( (string) get_option( 'seopilot_api_key', '' ) );
	}

	public function has_api_key() {
		return '' !== $this->get_api_key();
	}

	public function get_masked_api_key() {
		$key = $this->get_api_key();
		if ( strlen( $key ) < 16 ) {
			return '';
		}
		return substr( $key, 0, 12 ) . '••••••••' . substr( $key, -4 );
	}

	/**
	 * Perform HTTP request to FastAPI backend.
	 */
	private function request( $method, $endpoint, $body = null, $use_api_key = false, $timeout = 60 ) {
		$url     = $this->get_api_base_url() . '/' . ltrim( $endpoint, '/' );
		$headers = array(
			'Accept'              => 'application/json',
			'Content-Type'        => 'application/json',
			'X-SEOPilot-Site-URL' => home_url(),
		);

		if ( $use_api_key ) {
			$api_key = $this->get_api_key();
			if ( empty( $api_key ) ) {
				return new WP_Error( 'seopilot_no_key', 'No SEOPilot API key is configured.' );
			}
			$headers['X-SEOPilot-API-Key'] = $api_key;
		}

		$args = array(
			'method'    => strtoupper( $method ),
			'headers'   => $headers,
			'timeout'   => $timeout,
			'sslverify' => ( 0 === strpos( $url, 'https://' ) ),
		);

		if ( null !== $body && in_array( strtoupper( $method ), array( 'POST', 'PUT', 'PATCH' ), true ) ) {
			$args['body'] = wp_json_encode( $body );
		}

		$response = wp_remote_request( $url, $args );

		if ( is_wp_error( $response ) ) {
			return new WP_Error(
				'seopilot_connection_error',
				'Could not reach the SEOPilot backend: ' . $response->get_error_message()
			);
		}

		$status_code = wp_remote_retrieve_response_code( $response );
		$raw_body    = wp_remote_retrieve_body( $response );
		$decoded     = json_decode( $raw_body, true );

		if ( $status_code >= 400 ) {
			$msg = 'SEOPilot API returned an error.';
			if ( is_array( $decoded ) && ! empty( $decoded['detail'] ) ) {
				$msg = is_string( $decoded['detail'] ) ? $decoded['detail'] : wp_json_encode( $decoded['detail'] );
			} elseif ( is_array( $decoded ) && ! empty( $decoded['message'] ) ) {
				$msg = (string) $decoded['message'];
			}
			return new WP_Error(
				'seopilot_api_error',
				$msg,
				array(
					'status' => $status_code,
					'body'   => $decoded,
				)
			);
		}

		return is_array( $decoded ) ? $decoded : array();
	}

	/* -------------------------------------------------------------------------
	 * TYPE A: FREE WORDPRESS ACCESS (NO LOGIN / NO API KEY)
	 * ---------------------------------------------------------------------- */

	public function register_free_install() {
		global $wp_version;
		return $this->request(
			'POST',
			'/wordpress/free/register-install',
			array(
				'site_url'       => home_url(),
				'site_id'        => $this->get_site_id(),
				'wp_version'     => isset( $wp_version ) ? (string) $wp_version : '',
				'plugin_version' => SEOPILOT_VERSION,
			),
			false,
			10
		);
	}

	public function run_free_analysis( $target_url = '', $max_pages = 5 ) {
		$url = ! empty( $target_url ) ? esc_url_raw( $target_url ) : home_url();
		return $this->request(
			'POST',
			'/wordpress/free/analyze',
			array(
				'site_url'       => $url,
				'site_id'        => $this->get_site_id(),
				'max_pages'      => max( 1, min( 20, intval( $max_pages ) ) ),
				'plugin_version' => SEOPILOT_VERSION,
			),
			false,
			120
		);
	}

	public function get_free_reports() {
		$query = http_build_query(
			array(
				'site_id'  => $this->get_site_id(),
				'site_url' => home_url(),
			)
		);
		return $this->request( 'GET', '/wordpress/free/reports?' . $query, null, false, 30 );
	}

	public function get_free_report_by_id( $report_id ) {
		$query = http_build_query( array( 'site_id' => $this->get_site_id() ) );
		return $this->request( 'GET', '/wordpress/free/reports/' . rawurlencode( $report_id ) . '?' . $query, null, false, 30 );
	}

	/* -------------------------------------------------------------------------
	 * TYPE B: PREMIUM WORDPRESS ACCESS (API KEY VALIDATED BY BACKEND)
	 * ---------------------------------------------------------------------- */

	public function connect_account( $raw_api_key ) {
		global $wp_version;
		$clean_key = trim( sanitize_text_field( $raw_api_key ) );
		if ( empty( $clean_key ) ) {
			return new WP_Error( 'seopilot_empty_key', 'Please enter your SEOPilot API key.' );
		}

		// Temporarily save to send request, rollback if backend verification fails.
		$previous_key = $this->get_api_key();
		update_option( 'seopilot_api_key', $clean_key, false );

		$result = $this->request(
			'POST',
			'/wordpress/connect',
			array(
				'site_url'       => home_url(),
				'site_name'      => get_bloginfo( 'name' ),
				'site_id'        => $this->get_site_id(),
				'wp_version'     => isset( $wp_version ) ? (string) $wp_version : '',
				'plugin_version' => SEOPILOT_VERSION,
			),
			true,
			30
		);

		if ( is_wp_error( $result ) ) {
			if ( '' !== $previous_key ) {
				update_option( 'seopilot_api_key', $previous_key, false );
			} else {
				delete_option( 'seopilot_api_key' );
			}
			delete_transient( 'seopilot_verified_status' );
			return $result;
		}

		delete_transient( 'seopilot_verified_status' );
		return $result;
	}

	public function disconnect_account() {
		if ( $this->has_api_key() ) {
			$this->request( 'POST', '/wordpress/disconnect', array(), true, 15 );
		}
		delete_option( 'seopilot_api_key' );
		delete_transient( 'seopilot_verified_status' );
		return array(
			'connected' => false,
			'mode'      => 'free',
			'message'   => 'Disconnected from SEOPilot account. Free SEO features remain active.',
		);
	}

	/**
	 * Always verify actual subscription & permissions from the backend.
	 * Never trusts client-provided flags.
	 */
	public function get_verified_status( $force_refresh = false ) {
		$free_default = array(
			'connected'    => false,
			'mode'         => 'free',
			'account'      => null,
			'subscription' => array(
				'plan'      => 'free',
				'plan_name' => 'Free Plugin (No Login)',
				'status'    => 'active',
				'is_active' => false,
				'features'  => array(
					'standard_seo_analysis'  => true,
					'seo_issue_detection'    => true,
					'report_generation'      => true,
					'report_download'        => true,
					'ai_recommendations'     => false,
					'ai_seo_optimization'    => false,
					'ai_content_suggestions' => false,
					'premium_ai_tools'       => false,
				),
			),
			'credits'      => array(
				'initial'   => 0,
				'used'      => 0,
				'remaining' => 0,
			),
			'credit_costs' => array(),
		);

		if ( ! $this->has_api_key() ) {
			return $free_default;
		}

		if ( ! $force_refresh ) {
			$cached = get_transient( 'seopilot_verified_status' );
			if ( is_array( $cached ) ) {
				return $cached;
			}
		}

		$result = $this->request( 'GET', '/wordpress/status', null, true, 15 );
		if ( is_wp_error( $result ) ) {
			$free_default['connection_error'] = $result->get_error_message();
			return $free_default;
		}

		set_transient( 'seopilot_verified_status', $result, 60 );
		return $result;
	}

	public function run_premium_analysis( $target_url = '', $max_pages = 25 ) {
		$url = ! empty( $target_url ) ? esc_url_raw( $target_url ) : home_url();
		return $this->request(
			'POST',
			'/wordpress/analyze',
			array(
				'site_url'  => $url,
				'site_id'   => $this->get_site_id(),
				'max_pages' => max( 1, min( 200, intval( $max_pages ) ) ),
			),
			true,
			150
		);
	}

	public function get_premium_reports() {
		$query = http_build_query( array( 'site_id' => $this->get_site_id() ) );
		return $this->request( 'GET', '/wordpress/reports?' . $query, null, true, 30 );
	}

	public function run_ai_recommendations( $site_url, $report_id = '', $issues = array() ) {
		delete_transient( 'seopilot_verified_status' );
		return $this->request(
			'POST',
			'/wordpress/ai/recommendations',
			array(
				'site_url'  => esc_url_raw( $site_url ?: home_url() ),
				'report_id' => $report_id ?: null,
				'issues'    => is_array( $issues ) ? $issues : array(),
			),
			true,
			120
		);
	}

	public function run_ai_optimization( $payload ) {
		delete_transient( 'seopilot_verified_status' );
		return $this->request( 'POST', '/wordpress/ai/optimization', $payload, true, 120 );
	}

	public function run_ai_content_suggestions( $payload ) {
		delete_transient( 'seopilot_verified_status' );
		return $this->request( 'POST', '/wordpress/ai/content-suggestions', $payload, true, 120 );
	}

	public function get_credits() {
		return $this->request( 'GET', '/wordpress/credits', null, true, 20 );
	}
}
