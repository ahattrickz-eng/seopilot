<?php
/**
 * Downloadable SEO Report Exporter (HTML, CSV, JSON) for Free & Premium WordPress Users.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class SEOPilot_Reports {

	/** @var SEOPilot_API */
	private $api;

	public function __construct( SEOPilot_API $api ) {
		$this->api = $api;
	}

	public function init() {
		add_action( 'admin_post_seopilot_download_report', array( $this, 'handle_download' ) );
	}

	/**
	 * Cache latest report locally so downloads are fast even for Free users.
	 */
	public function cache_report( $report ) {
		if ( ! is_array( $report ) || empty( $report['id'] ) ) {
			return;
		}
		$stored = get_option( 'seopilot_local_reports', array() );
		if ( ! is_array( $stored ) ) {
			$stored = array();
		}
		$stored[ $report['id'] ] = $report;
		// Keep last 15 reports in option cache
		if ( count( $stored ) > 15 ) {
			$stored = array_slice( $stored, -15, null, true );
		}
		update_option( 'seopilot_local_reports', $stored, false );
	}

	public function get_cached_reports() {
		$stored = get_option( 'seopilot_local_reports', array() );
		if ( ! is_array( $stored ) ) {
			return array();
		}
		return array_values( array_reverse( $stored ) );
	}

	public function handle_download() {
		if ( ! current_user_can( 'manage_options' ) ) {
			wp_die( 'Unauthorized', 403 );
		}
		check_admin_referer( 'seopilot_download_report' );

		$report_id = isset( $_GET['report_id'] ) ? sanitize_text_field( wp_unslash( $_GET['report_id'] ) ) : '';
		$format    = isset( $_GET['format'] ) ? sanitize_key( wp_unslash( $_GET['format'] ) ) : 'html';

		$stored = get_option( 'seopilot_local_reports', array() );
		$report = ( is_array( $stored ) && isset( $stored[ $report_id ] ) ) ? $stored[ $report_id ] : null;

		if ( ! $report && $report_id ) {
			$remote = $this->api->get_free_report_by_id( $report_id );
			if ( ! is_wp_error( $remote ) && ! empty( $remote['report'] ) ) {
				$report = $remote['report'];
			}
		}

		if ( ! $report ) {
			wp_die( 'SEO Report not found. Please run an analysis first.', 404 );
		}

		$slug = sanitize_title( wp_parse_url( $report['site_url'] ?? home_url(), PHP_URL_HOST ) ?: 'website' );
		$date = gmdate( 'Y-m-d' );

		if ( 'json' === $format ) {
			header( 'Content-Type: application/json; charset=utf-8' );
			header( 'Content-Disposition: attachment; filename="seopilot-report-' . $slug . '-' . $date . '.json"' );
			echo wp_json_encode( $report, JSON_PRETTY_PRINT );
			exit;
		}

		if ( 'csv' === $format ) {
			header( 'Content-Type: text/csv; charset=utf-8' );
			header( 'Content-Disposition: attachment; filename="seopilot-issues-' . $slug . '-' . $date . '.csv"' );
			$out = fopen( 'php://output', 'w' );
			fputcsv( $out, array( 'Title', 'Category', 'Severity', 'Affected Pages', 'Suggested Fix' ) );
			foreach ( ( $report['issues'] ?? array() ) as $issue ) {
				fputcsv(
					$out,
					array(
						$issue['title'] ?? '',
						$issue['category'] ?? '',
						$issue['severity'] ?? '',
						$issue['affected_pages_count'] ?? ( $issue['affected_count'] ?? 1 ),
						$issue['suggested_fix'] ?? '',
					)
				);
			}
			fclose( $out );
			exit;
		}

		// Default: Clean printable HTML SEO Report
		header( 'Content-Type: text/html; charset=utf-8' );
		header( 'Content-Disposition: attachment; filename="seopilot-report-' . $slug . '-' . $date . '.html"' );
		$score  = intval( $report['score'] ?? 0 );
		$grade  = esc_html( $report['grade'] ?? 'N/A' );
		$url    = esc_html( $report['site_url'] ?? home_url() );
		$pages  = intval( $report['pages_scanned'] ?? 0 );
		$issues = is_array( $report['issues'] ?? null ) ? $report['issues'] : array();

		echo '<!DOCTYPE html><html><head><meta charset="utf-8"><title>SEOPilot SEO Report - ' . $url . '</title>';
		echo '<style>body{font-family:Arial,sans-serif;color:#172033;margin:32px;background:#f8faff}h1{color:#5856e8}.meta{background:#fff;padding:18px;border-radius:10px;border:1px solid #e2e8f0;margin-bottom:20px}table{width:100%;border-collapse:collapse;background:#fff}th,td{padding:10px 12px;border:1px solid #e2e8f0;text-align:left;font-size:13px}th{background:#111a2c;color:#fff}</style>';
		echo '</head><body>';
		echo '<h1>SEOPilot – SEO Analysis Report</h1>';
		echo '<div class="meta"><strong>Website:</strong> ' . $url . '<br><strong>SEO Score:</strong> ' . $score . '/100 (' . $grade . ')<br><strong>Pages Scanned:</strong> ' . $pages . '<br><strong>Total Issues:</strong> ' . count( $issues ) . '<br><strong>Generated:</strong> ' . esc_html( gmdate( 'Y-m-d H:i:s' ) . ' UTC' ) . '</div>';
		echo '<table><thead><tr><th>Issue</th><th>Category</th><th>Severity</th><th>Pages</th><th>Recommended Fix</th></tr></thead><tbody>';
		foreach ( $issues as $iss ) {
			echo '<tr><td>' . esc_html( $iss['title'] ?? '' ) . '</td><td>' . esc_html( $iss['category'] ?? '' ) . '</td><td>' . esc_html( $iss['severity'] ?? '' ) . '</td><td>' . intval( $iss['affected_pages_count'] ?? 1 ) . '</td><td>' . esc_html( $iss['suggested_fix'] ?? '' ) . '</td></tr>';
		}
		echo '</tbody></table></body></html>';
		exit;
	}
}
