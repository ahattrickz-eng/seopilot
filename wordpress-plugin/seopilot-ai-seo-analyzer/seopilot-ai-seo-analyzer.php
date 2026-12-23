<?php
/**
 * Plugin Name:       SEOPILOT – AI SEO ANALYZER
 * Plugin URI:        https://seopilot.example.com
 * Description:       Instant SEO Analysis, Issue Detection, and Downloadable Reports without login — plus optional AI Recommendations, AI SEO Optimization, and Content Suggestions when connected to a SEOPilot Professional or Business subscription.
 * Version:           1.0.0
 * Author:            SEOPilot
 * Author URI:        https://seopilot.example.com
 * License:           GPL-2.0-or-later
 * Text Domain:       seopilot-ai-seo-analyzer
 * Requires at least: 5.8
 * Requires PHP:      7.4
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'SEOPILOT_VERSION', '1.0.0' );
define( 'SEOPILOT_PLUGIN_DIR', plugin_dir_path( __FILE__ ) );
define( 'SEOPILOT_PLUGIN_URL', plugin_dir_url( __FILE__ ) );

// Default backend API & website URLs (configurable in Settings tab)
if ( ! defined( 'SEOPILOT_DEFAULT_API_URL' ) ) {
	define( 'SEOPILOT_DEFAULT_API_URL', 'http://localhost:8000/api' );
}
if ( ! defined( 'SEOPILOT_DEFAULT_WEB_URL' ) ) {
	define( 'SEOPILOT_DEFAULT_WEB_URL', 'http://localhost:5173' );
}

require_once SEOPILOT_PLUGIN_DIR . 'includes/class-seopilot-api.php';
require_once SEOPILOT_PLUGIN_DIR . 'includes/class-seopilot-reports.php';
require_once SEOPILOT_PLUGIN_DIR . 'includes/class-seopilot-admin.php';

/**
 * Plugin activation: create persistent anonymous site_id and record measurable install ping.
 * Free users do NOT need any account, login, or API key.
 */
function seopilot_activate_plugin() {
	if ( ! get_option( 'seopilot_site_id' ) ) {
		update_option( 'seopilot_site_id', wp_generate_uuid4(), false );
	}
	if ( ! get_option( 'seopilot_api_url' ) ) {
		update_option( 'seopilot_api_url', SEOPILOT_DEFAULT_API_URL );
	}
	if ( ! get_option( 'seopilot_web_url' ) ) {
		update_option( 'seopilot_web_url', SEOPILOT_DEFAULT_WEB_URL );
	}

	$api = new SEOPilot_API();
	$api->register_free_install();
}
register_activation_hook( __FILE__, 'seopilot_activate_plugin' );

/**
 * Plugin deactivation: clean up transient caches while preserving settings.
 */
function seopilot_deactivate_plugin() {
	delete_transient( 'seopilot_verified_status' );
}
register_deactivation_hook( __FILE__, 'seopilot_deactivate_plugin' );

/**
 * Bootstrap admin UI and AJAX / report download handlers.
 */
function seopilot_init_plugin() {
	$api     = new SEOPilot_API();
	$reports = new SEOPilot_Reports( $api );
	$admin   = new SEOPilot_Admin( $api, $reports );

	$admin->init();
	$reports->init();
}
add_action( 'plugins_loaded', 'seopilot_init_plugin' );
